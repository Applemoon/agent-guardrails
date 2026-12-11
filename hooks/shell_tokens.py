"""Shell command parsing shared by the Bash PreToolUse hooks.

A command is split into tokens by POSIX shlex with the shell operators as their own tokens. A `$(...)`
or backtick pair stays one word with its text intact, and what it runs follows the line as commands of
its own. Anything shlex cannot parse (unbalanced quotes, often an apostrophe inside a heredoc body)
raises ValueError; every hook decides for itself what an unparsed command means, and none grants
anything on one.
"""

import os
import re
import shlex

PIPES = {"|", "|&"}
TERMINATORS = {"&&", "||", ";", "&"}
SEPARATORS = PIPES | TERMINATORS | {"(", ")"}
REDIRECTS = {">", ">>", "<", "<<", "<<<", ">&", "<&", "&>", ">|"}
# git global options that take their value as the next token
GIT_OPTS_WITH_ARG = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--exec-path"}
# command prefixes that run the next word: `VAR=1 git ...`, `env git ...`, `timeout 60 mvn ...`
WRAPPERS = {"env", "command", "nice", "nohup", "time", "exec", "builtin", "timeout", "caffeinate"}
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
# words after which the next word is still a command: `do rm -rf x`, `then git reset --hard`
KEYWORDS = {"if", "then", "elif", "else", "while", "until", "do", "!", "{"}
# shlex returns a run of punctuation as one token, `);` for `(a); b`
PUNCTUATION_RUN = re.compile(r"^[();<>&|]+$")
OPERATOR = re.compile(r"&&|\|\||\|&|<<<|<<|>>|>&|<&|&>|>\||[();<>&|]")
# what may stand right before a `#` that starts a comment
BEFORE_COMMENT = {" ", "\t", " ; ", ";", "&", "|", "(", ")"}
# `<<EOF`, `<<-'EOF'`, `<<\EOF`: group 1 is set when the delimiter is quoted, so the body is literal
HEREDOC_START = re.compile(r"(?<!<)<<-?[ \t]*([\\'\"])?([A-Za-z_]\w*)['\"]?")
# a substitution waits out shlex behind this mark
MARK = ""
MARKED = re.compile(f"{MARK}(\\d+){MARK}")
# the body of a heredoc that `cat` only prints: `$(cat <<'EOF' ...)` carries a message, not commands
CAT_BODY = re.compile(r"(?ms)(\bcat\b[^\n|]*<<-?[ \t]*[\\'\"]?([A-Za-z_]\w*)[^\n|]*\n).*?^\t*\2[ \t]*$")
# a heredoc body is read as commands only when its line feeds a shell: `bash <<EOF`, `cat <<EOF | ssh h`
SHELL_LINE = re.compile(r"(?<![\w.-])(?:bash|sh|zsh|dash|ksh|ssh|eval|source)(?![\w-])")


def heredoc_end(text, start, delimiter):
    """The index right after the line that closes a heredoc whose body starts at `start`."""
    end = re.compile(rf"(?m)^\t*{delimiter}[ \t]*$").search(text, start)
    return end.end() if end else len(text)


def substitution_end(text, i, closer):
    """The index of the `)` or backtick that closes the substitution whose inside starts at `i`, or
    None. A closer in quotes, in nested parentheses or in a heredoc body does not count."""
    quote, depth, heredocs = None, 0, []
    while i < len(text):
        char = text[i]
        if char == "\\" and quote != "'":
            i += 2
            continue
        if closer == "`":
            if char == "`":
                return i
        elif quote:
            if char == quote:
                quote = None
            elif quote == '"' and text.startswith("$(", i):
                end = substitution_end(text, i + 2, ")")
                if end is None:
                    return None
                i = end
        elif char in "'\"":
            quote = char
        elif char == "(":
            depth += 1
        elif char == ")":
            if not depth:
                return i
            depth -= 1
        elif char == "\n" and heredocs:
            i += 1
            for delimiter in heredocs:
                i = heredoc_end(text, i, delimiter)
            heredocs = []
            continue
        else:
            heredoc = HEREDOC_START.match(text, i)
            if heredoc:
                heredocs.append(heredoc[2])
                i = heredoc.end()
                continue
        i += 1
    return None


def body_substitutions(body):
    """The (text, inside) pairs of every `$(...)` and backtick pair in an unquoted heredoc body: the
    shell runs them whatever program reads the rest."""
    found, i = [], 0
    while i < len(body):
        char = body[i]
        if char == "\\":
            i += 2
            continue
        if char == "`" or body.startswith("$(", i):
            start = i + (1 if char == "`" else 2)
            end = substitution_end(body, start, "`" if char == "`" else ")")
            if end is not None:
                found.append((body[i:end + 1], body[start:end]))
                i = end
        i += 1
    return found


def normalize(command):
    """(text, substitutions): comments dropped, backslash-continued lines joined, the other newlines
    turned into `;` and every `$(...)` or backtick pair swapped for a mark. A substitution is the pair
    (its whole text, what it runs)."""
    command = command.replace(MARK, "")
    out, substitutions, quote, i = [], [], None, 0
    heredocs, literal_until = [], 0         # inside a quoted heredoc body nothing is substituted
    while i < len(command):
        char = command[i]
        if char == "\\" and quote != "'" and i + 1 < len(command):
            if command[i + 1] != "\n":
                out.append(command[i:i + 2])
            i += 2
            continue
        if quote != "'" and i >= literal_until and (char == "`" or command.startswith("$(", i)):
            start = i + (1 if char == "`" else 2)
            end = substitution_end(command, start, "`" if char == "`" else ")")
            if end is not None:
                out.append(f"{MARK}{len(substitutions)}{MARK}")
                substitutions.append((command[i:end + 1], command[start:end]))
                i = end + 1
                continue
        if char == "#" and quote is None and (not out or out[-1] in BEFORE_COMMENT):
            end = command.find("\n", i)
            i = len(command) if end < 0 else end
            continue
        if quote is None:
            heredoc = HEREDOC_START.match(command, i)
            if heredoc:
                heredocs.append((heredoc[2], bool(heredoc[1])))
                out.append(heredoc[0])
                i = heredoc.end()
                continue
        if char == "\n" and quote is None and heredocs:
            end = i + 1
            reads_body = SHELL_LINE.search(command, command.rfind("\n", 0, i) + 1, i)
            for delimiter, quoted in heredocs:
                body = end
                end = heredoc_end(command, end, delimiter)
                if quoted:
                    literal_until = end
                if not reads_body and not quoted:
                    substitutions += body_substitutions(command[body:end])
            heredocs = []
            if not reads_body:          # the body is text for a program, not shell: skip it whole
                out.append(" ; ")
                i = end
                continue
        if quote is None and char in "'\"":
            quote = char
        elif char == quote:
            quote = None
        out.append(" ; " if char == "\n" else char)
        i += 1
    return "".join(out), substitutions


def tokenize(command):
    text, substitutions = normalize(command)
    lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""               # comments are gone already; a `#` inside a word is not one
    tokens = []
    for token in lexer:
        if PUNCTUATION_RUN.match(token):
            tokens += OPERATOR.findall(token)
        else:
            tokens.append(MARKED.sub(lambda mark: substitutions[int(mark[1])][0], token))
    # what a substitution runs is judged as commands of its own, after the line that holds it
    for _, inside in substitutions:
        try:
            tokens += [";", *tokenize(CAT_BODY.sub(r"\1\2", inside))]
        except ValueError:
            pass                        # the line itself is parsed; only this inside stays unread
    return tokens


def segments(tokens):
    """Yield (words, separator_after) for every simple command; separator_after is None at the end."""
    words = []
    for tok in tokens:
        if tok in SEPARATORS:
            yield words, tok
            words = []
        else:
            words.append(tok)
    yield words, None


def strip_prefix(words):
    """Drop leading assignments and wrappers, so `GIT_EDITOR=true env git commit` starts at `git`."""
    i = 0
    while i < len(words):
        word = words[i]
        if ASSIGNMENT.match(word) or word in KEYWORDS:
            i += 1
            continue
        name = os.path.basename(word)
        if name not in WRAPPERS:
            break
        i += 1
        while i < len(words) and (words[i].startswith("-") or ASSIGNMENT.match(words[i])):
            i += 1
        if name == "timeout" and i < len(words):
            i += 1                      # the duration
    return words[i:]


def command_words(tokens):
    """Yield (index, basename) of every command word: the first word of a simple command, after its
    assignments and wrappers."""
    expect, in_prefix_of = True, None
    for i, tok in enumerate(tokens):
        if tok in SEPARATORS:
            expect, in_prefix_of = True, None
            continue
        if not expect:
            continue
        if ASSIGNMENT.match(tok) or tok in KEYWORDS or (in_prefix_of and tok.startswith("-")):
            continue
        if in_prefix_of == "timeout":
            in_prefix_of = "timeout-done"   # the duration
            continue
        name = os.path.basename(tok)
        if name in WRAPPERS:
            in_prefix_of = name
            continue
        yield i, name
        expect, in_prefix_of = False, None


def strip_redirects(words):
    """Drop redirections from a simple command: shlex splits `2>&1` into `2`, `>&`, `1` and
    `>/dev/null` into `>`, `/dev/null`, and none of them is an argument of the command."""
    out, i = [], 0
    while i < len(words):
        if words[i] in REDIRECTS:
            i += 2                      # the operator and its target
            continue
        if words[i].isdigit() and i + 1 < len(words) and words[i + 1] in REDIRECTS:
            i += 1                      # the descriptor before the operator: the `2` of `2>&1`
            continue
        out.append(words[i])
        i += 1
    return out


def git_call(words):
    """(global_options, subcommand, args) when the segment runs git, else None."""
    words = strip_prefix(strip_redirects(words))
    if not words or os.path.basename(words[0]) != "git":
        return None
    opts, j = [], 1
    while j < len(words) and words[j].startswith("-"):
        if words[j] in GIT_OPTS_WITH_ARG and j + 1 < len(words):
            opts += words[j:j + 2]
            j += 2
        else:
            opts.append(words[j])
            j += 1
    if j >= len(words):
        return opts, None, []
    return opts, words[j], words[j + 1:]


def decision(kind, reason):
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": kind,
            "permissionDecisionReason": reason,
        }
    }
