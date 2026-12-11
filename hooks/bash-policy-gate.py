#!/usr/bin/env python3
r"""Bash rules that were prose, or literal `ask` patterns, and are recognisable in the command itself.

git commit:
- a heredoc -> deny: it hangs until the timeout; use several -m;
- no explicit paths, or a sweep (-a, `.`, a glob, a directory) -> deny: a bare commit takes the whole index;
- `--pathspec-from-file` -> deny: the hook cannot see the list, and one built from the index is the whole index.
  `--amend --only` without paths changes the message alone and passes.
  These are a wrong form, not a risk: the deny names the form to use, so the agent retries without
  a prompt. A form that is really needed goes to him to run with `!`.

Destructive local git -> ask, whatever the order of the flags (a settings `ask` pattern matches one
literal order only, `git branch -df x` slipped past one):
- `branch` -f, -M, -C, and delete+force or -D of a branch whose changes a long-lived remote branch lacks.
  -D passes when nothing is lost: every commit of the branch is on a long-lived remote branch (the
  default one, `*-patch`, `*-release`, `dev-*`, `env-*`), or its own commits, taken as one diff, match a
  commit there by patch-id - the MR was squashed or picked. A feature branch's remote-tracking ref does
  not count: it outlives the branch on the server until a prune. Any doubt asks: the repo cannot be
  told (a `cd` in the command, anything before `git`), a remote-tracking branch (-r), a name git does
  not resolve, a merge among the branch's own commits, more than 50 of them;
- `checkout` -f, -B, -p, `.`, and a checkout of paths (`<rev> -- <paths>`, `--ours`) that would overwrite
  what no commit holds: a change, a staged change, a conflict, an untracked or ignored file under them -
  the prompt names them. Paths `git status` shows clean pass: HEAD holds their content, and
  `git checkout HEAD -- <paths>` brings it back. Any doubt
  asks: a `cd`, anything before `git`, `-c`, a variable or a brace in a path, git not answering;
- `restore` of paths by the same rule; `--staged` alone touches only the index and passes;
- `reset --hard` unless the tree is clean, untracked files included, and HEAD is an ancestor of the
  target: a sync to `origin/<branch>` passes, dropping a commit asks;
- `switch` -f/--discard-changes/-C;
- `worktree remove` with -f/--force anywhere.

rm (permissions.md: irreversible actions are not the agent's to take silently): a recursive rm,
whatever the order of the flags, also behind sudo, xargs or find -exec -> ask: it bypasses the Bin,
while `trash` is undone from it. `git rm -r` stages a removal and passes.

mvn (never clip a long build): a build (a lifecycle phase) whose pipeline ends in
head/tail -> deny: the pipe returns tail's exit code, so BUILD FAILURE looks green, and the clipped
log costs a re-run. `mvn help:evaluate ... | tail -1` is not a build and passes.

sed (a word-boundary replacement): `\b`, `\<` or `\>` in the arguments of
macOS sed, also behind xargs or find -exec -> deny: BSD sed matches nothing with them and replaces
nothing, silently. `perl -pi`, `[[:<:]]word[[:>:]]` and gsed pass.

zsh (each command reads at a glance): a parameter flag `${(f)…}`, `${(@f)…}`,
any `${(` -> deny: the harness cannot parse the command and he gets a prompt for it - the rule's text did
not hold. A grep for the literal `${(` is denied too; it goes as a script file.

Only deny/ask, never allow. destructive-push-gate.py covers pushes separately.
"""

import json
import os
import re
import subprocess
import sys

from shell_tokens import (PIPES, TERMINATORS, command_words, decision, git_call, segments, strip_prefix,
                          strip_redirects, tokenize)

HEREDOC = "A heredoc in git commit hangs until the timeout - use several -m flags"
ONLY_HIM = "if exactly this form is needed, ask the user to run it with !"
NO_PATHS = ("git commit without explicit paths takes the whole index, other people's staged changes too - "
            "put the paths in the command: git commit -m ... -- <files> (git add a new file first); "
            "an empty commit - git commit --allow-empty --only -m ...; the end of a merge - "
            "GIT_EDITOR=true git merge --continue; " + ONLY_HIM)
SWEEP = ("git commit with -a/./a glob/a directory takes every changed file - list the files: "
         "git commit -m ... -- <file> <file>; " + ONLY_HIM)
PATHSPEC_FILE = ("git commit --pathspec-from-file: the hook cannot see the list, and a list built from the index "
                 "is the whole index - put the files in the command: git commit -m ... -- <files>; " + ONLY_HIM)
BRANCH = "git branch that force-deletes or overwrites a branch - needs an explicit OK"
BRANCH_UNIQUE = ("git branch -D: the branch has changes that no long-lived remote branch holds, or the hook "
                 "cannot tell which repo it is in (a cd in the command - delete with git -C <repo>) - "
                 "needs an explicit OK")
MOVES_DIR = re.compile(r"(^|[\s;&|(])(cd|pushd|popd)(\s|$)")
CHECKOUT = "git checkout with -f/-B/-p/--pathspec-from-file reverts local changes - needs an explicit OK"
WHOLE_TREE = "git {sub} over the whole tree (.) reverts every local change - needs an explicit OK"
OVERWRITES = "git {sub} would overwrite what no commit holds: {paths} - needs an explicit OK"
UNSURE_PATHS = ("git {sub} with paths: the hook cannot check them for uncommitted changes (a cd or a prefix "
                "before git, -c, a variable or a brace in a path, git did not answer) - needs an explicit OK")
RESTORE_PATCH = "git restore -p/--pathspec-from-file: the hook cannot see which changes go - needs an explicit OK"
RESET_HARD = ("git reset --hard drops uncommitted changes or commits the target lacks, "
              "or the hook cannot check it - needs an explicit OK")
SWITCH = "git switch with -f/--discard-changes/-C drops changes or overwrites a branch - needs an explicit OK"
WORKTREE = "git worktree remove --force destroys a worktree with uncommitted changes - needs an explicit OK"
RM = "rm -r deletes a tree past the Trash - trash <paths> can be undone from the Bin, otherwise needs an explicit OK"
MVN_CLIP = "mvn | head/tail hides BUILD FAILURE and clips the output - send the log to a file and read slices"
SED_WB = ("sed on macOS does not know \\b, \\< and \\> and silently replaces nothing - "
          "perl -pi -e 's/\\bold\\b/new/g' or [[:<:]]old[[:>:]]")
ZSH_FLAG = ("A zsh parameter flag (${(f)…}, ${(@f)…}) makes the command unparsable and costs the user a prompt - "
            "split it into simple calls or a script file in the scratchpad")

COMMIT_SHORT_WITH_VALUE = set("mFCct")
COMMIT_LONG_WITH_VALUE = {"--message", "--file", "--reuse-message", "--reedit-message", "--author", "--date",
                          "--fixup", "--squash", "--template", "--cleanup", "--trailer", "--pathspec-from-file"}
RESTORE_SHORT_WITH_VALUE = set("sU")
RESTORE_LONG_WITH_VALUE = {"--source", "--unified", "--inter-hunk-context", "--conflict"}
# global options that change what the command sees without the hook seeing it: -c core.worktree=...
CONFIG_OPTS = {"-c", "--config-env"}
# a path the shell rewrites before git gets it: a variable, a substitution, a brace expansion
SHELL_REWRITES = re.compile(r"[$`{]")
SHOWN_PATHS = 3           # the paths a prompt names, the rest only counted
MVN_PHASES = {"clean", "validate", "compile", "test-compile", "test", "package", "verify", "install",
              "deploy", "integration-test", "site"}
# commands that run another one further along their own words: `sudo rm`, `xargs sed`, `find -exec rm`
LAUNCHERS = {"sudo", "doas", "xargs", "find"}
FIND_EXEC = {"-exec", "-execdir", "-ok", "-okdir"}
# an unescaped \b, \< or \>: an odd run of backslashes before the letter (`a\\b` is a literal backslash)
SED_WORD_BOUNDARY = re.compile(r"(?<!\\)(?:\\\\)*\\[b<>]")
ZSH_PARAM_FLAG = re.compile(r"\$\{\(")
# remote branches that a merge does not delete: what they hold stays on the server
LONG_LIVED = re.compile(r"refs/remotes/[^/]+/(HEAD|main|master|develop|dev-[^/]+|env-[^/]+|[^/]+-patch|[^/]+-release)")
MAX_OWN_COMMITS = 50      # more commits off the long-lived branches than this -> ask
SQUASH_SCAN = 500         # the newest commits of the long-lived branches searched for the squash


# --- git commit ---------------------------------------------------------------------------------

def work_dir(opts, cwd):
    """The directory git resolves paths against: cwd, then each -C in turn."""
    base = cwd or os.getcwd()
    i = 0
    while i < len(opts):
        if opts[i] == "-C" and i + 1 < len(opts):
            base = os.path.join(base, os.path.expanduser(opts[i + 1]))
            i += 2
            continue
        i += 1
    return base


def commit_verdict(words, args, opts=(), cwd=None):
    if "<<" in words or any("$(" in w and "<<" in w for w in words):
        return "deny", HEREDOC
    for n, arg in enumerate(args):
        prev = args[n - 1] if n else ""
    paths, sweep, only, from_file = [], False, False, False
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--":
            paths += args[i + 1:]
            break
        if arg.startswith("--"):
            name = arg.split("=", 1)[0]
            sweep |= name == "--all"
            only |= name == "--only"
            from_file |= name == "--pathspec-from-file"
            i += 2 if name in COMMIT_LONG_WITH_VALUE and "=" not in arg else 1
            continue
        if arg.startswith("-") and len(arg) > 1:
            cluster = arg[1:]
            for k, ch in enumerate(cluster):
                sweep |= ch == "a"
                only |= ch == "o"
                if ch in COMMIT_SHORT_WITH_VALUE:
                    if k == len(cluster) - 1:
                        i += 1          # the value is the next token
                    break               # otherwise the rest of the cluster is the glued value
            i += 1
            continue
        paths.append(arg)
        i += 1
    sweep |= any(p in (".", ":/") or p.startswith(":(") or any(c in p for c in "*?[") for p in paths)
    base = work_dir(opts, cwd)
    # a link to a directory is one file to git (mode 120000), not a sweep
    full = [os.path.join(base, os.path.expanduser(p)) for p in paths]
    sweep |= any(os.path.isdir(f) and not os.path.islink(f) for f in full)
    # `--only` with no paths leaves the index out: with --amend it changes the message alone, with
    # --allow-empty it makes an empty commit (git-commit(1), --only)
    amend_message_only = only and not paths and ("--amend" in args or "--allow-empty" in args)
    if sweep:
        return "deny", SWEEP
    if from_file:
        return "deny", PATHSPEC_FILE
    if not paths and not amend_message_only:
        return "deny", NO_PATHS
    return None


# --- destructive local git ----------------------------------------------------------------------

def short_flags(arg):
    return arg[1:] if arg.startswith("-") and not arg.startswith("--") else ""


def branch_verdict(opts, args, cwd, located):
    delete = force = remote = False
    names, rest = [], False
    for arg in args:
        if rest or not arg.startswith("-"):
            names.append(arg)
            continue
        if arg == "--":
            rest = True
            continue
        name = arg.split("=", 1)[0]
        flags = short_flags(arg)
        if "M" in flags or "C" in flags:
            return "ask", BRANCH
        delete |= name == "--delete" or "d" in flags or "D" in flags
        force |= name == "--force" or "f" in flags or "D" in flags
        remote |= name == "--remotes" or "r" in flags
    if not force:
        return None
    if not delete:
        return "ask", BRANCH                      # -f <branch> <ref>: a reset
    if names and located and not remote and all(nothing_lost(opts, cwd, n) for n in names):
        return None                               # the long-lived remote branches hold every change
    return "ask", BRANCH_UNIQUE


def git_base(opts):
    """`git` with the options that pick the repo: -C, --git-dir, --work-tree. Never -c: config can run code."""
    base = ["git"]
    i = 0
    while i < len(opts):
        if opts[i] in ("-C", "--git-dir", "--work-tree") and i + 1 < len(opts):
            base += [opts[i], os.path.expanduser(opts[i + 1])]  # the shell expands `-C ~/repo`, subprocess does not
            i += 2
            continue
        if opts[i].startswith(("--git-dir=", "--work-tree=")):
            base.append(opts[i])
        i += 1
    return base


def git_out(opts, cwd, args, stdin=None, timeout=3):
    """The stdout of a git call, or None on any failure."""
    try:
        out = subprocess.run(git_base(opts) + args, cwd=cwd or None, capture_output=True, input=stdin,
                             encoding="utf-8", errors="replace", timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout if out.returncode == 0 else None


def nothing_lost(opts, cwd, branch):
    """Do the long-lived remote branches hold every change of the local `branch`? Any doubt -> False.

    Yes when each commit of the branch is reachable from one of them, or when the branch's own commits,
    taken as one diff from their base, match by patch-id a commit there: the MR was squashed or the
    commit picked. A feature branch's remote-tracking ref does not count.
    """
    ref = "refs/heads/" + branch
    if git_out(opts, cwd, ["rev-parse", "--verify", "-q", "--end-of-options", ref]) is None:
        return False
    refs = git_out(opts, cwd, ["for-each-ref", "--format=%(refname)", "refs/remotes"])
    long_lived = [r for r in (refs or "").split() if LONG_LIVED.fullmatch(r)]
    if not long_lived:
        return False
    own = git_out(opts, cwd, ["rev-list", "--reverse", ref, "--not", *long_lived])
    if own is None:
        return False
    own = own.split()
    if not own:
        return True
    if len(own) > MAX_OWN_COMMITS:
        return False
    parents = (git_out(opts, cwd, ["rev-list", "--parents", "-n", "1", own[0]]) or "").split()
    if len(parents) != 2:
        return False                              # a root commit or a merge: no single base
    base = parents[1]
    if git_out(opts, cwd, ["rev-list", "--merges", "-n", "1", ref, "--not", base]):
        return False                              # a merge among the own commits: its diff is not the MR's
    wanted = patch_ids(opts, cwd, git_out(opts, cwd, ["diff", "--no-renames", base, ref]))
    if len(wanted) != 1:
        return False                              # an empty diff, or no answer
    log = git_out(opts, cwd, ["log", "-p", "--no-renames", "--no-merges", f"-n{SQUASH_SCAN}", "--format=commit %H",
                              *long_lived, "--not", base], timeout=10)
    return bool(wanted & patch_ids(opts, cwd, log))


def patch_ids(opts, cwd, patch):
    """The stable patch-ids of a patch text, empty on no text or no answer."""
    if not patch:
        return set()
    out = git_out(opts, cwd, ["patch-id", "--stable"], stdin=patch, timeout=10)
    return {line.split()[0] for line in (out or "").splitlines() if line.strip()}


def resolves(opts, cwd, rev):
    """Is `rev` a revision (or a remote branch checkout would track)? Any doubt -> False."""
    base = git_base(opts)
    try:
        for probe in (["rev-parse", "--verify", "-q", "--end-of-options", rev + "^{commit}"],
                      ["show-ref", "--verify", "-q", "refs/remotes/origin/" + rev]):
            if subprocess.run(base + probe, cwd=cwd or None, capture_output=True, timeout=3).returncode == 0:
                return True
    except (OSError, subprocess.SubprocessError):
        return False
    return False


def overwritten(opts, cwd, paths):
    """What a checkout or restore of `paths` would overwrite that no commit holds: the paths `git status`
    lists under them - changed, staged, unmerged, untracked or ignored. None when git does not answer."""
    out = git_out(opts, cwd, ["status", "--porcelain", "--untracked-files=all", "--ignored=matching", "--",
                              *[os.path.expanduser(p) for p in paths]], timeout=10)
    return None if out is None else [line[3:] for line in out.splitlines() if line.strip()]


def paths_verdict(sub, opts, cwd, located, paths):
    """Ask when a checkout or restore of `paths` would overwrite what no commit holds, or when the hook
    cannot look at the very files git will touch."""
    if not paths:
        return None
    if "." in paths:
        return "ask", WHOLE_TREE.format(sub=sub)
    sure = located and not any(SHELL_REWRITES.search(p) for p in paths)
    lost = overwritten(opts, cwd, paths) if sure else None
    if lost is None:
        return "ask", UNSURE_PATHS.format(sub=sub)
    if lost:
        more = len(lost) - SHOWN_PATHS
        named = ", ".join(lost[:SHOWN_PATHS]) + (f" and {more} more" if more > 0 else "")
        return "ask", OVERWRITES.format(sub=sub, paths=named)
    return None


def checkout_verdict(opts, args, cwd, located):
    i, positional, paths = 0, [], None
    while i < len(args):
        arg = args[i]
        if arg == "--":
            paths = args[i + 1:]
            break
        name = arg.split("=", 1)[0]
        flags = short_flags(arg)
        if name in ("--force", "--patch", "--pathspec-from-file") or any(c in flags for c in "fBp"):
            return "ask", CHECKOUT
        if arg in ("-b", "--orphan") or (flags.endswith("b") and len(flags) > 1):
            i += 2                      # the new branch name
            continue
        if not arg.startswith("-"):
            positional.append(arg)
        i += 1
    if paths is None:
        # no `--`: git takes the first word for a revision when it is one, the rest for paths
        if positional[:1] and (positional[0] == "-" or resolves(opts, cwd, positional[0])):
            positional = positional[1:]
        paths = positional
    return paths_verdict("checkout", opts, cwd, located, paths)


def restore_verdict(opts, args, cwd, located):
    staged = worktree = False
    paths, i = [], 0
    while i < len(args):
        arg = args[i]
        if arg == "--":
            paths += args[i + 1:]
            break
        if arg.startswith("--"):
            name = arg.split("=", 1)[0]
            if name in ("--patch", "--pathspec-from-file"):
                return "ask", RESTORE_PATCH
            staged |= name == "--staged"
            worktree |= name == "--worktree"
            i += 2 if name in RESTORE_LONG_WITH_VALUE and "=" not in arg else 1
            continue
        if arg.startswith("-") and len(arg) > 1:
            cluster = arg[1:]
            for k, ch in enumerate(cluster):
                if ch == "p":
                    return "ask", RESTORE_PATCH
                staged |= ch == "S"
                worktree |= ch == "W"
                if ch in RESTORE_SHORT_WITH_VALUE:
                    if k == len(cluster) - 1:
                        i += 1          # the value is the next token
                    break               # otherwise the rest of the cluster is the glued value: -s2.4.21-patch
            i += 1
            continue
        paths.append(arg)
        i += 1
    if staged and not worktree:
        return None                     # the index alone: the files stay as they are
    return paths_verdict("restore", opts, cwd, located, paths)


def reset_verdict(opts, args, cwd, located):
    if "--hard" not in args:
        return None
    revs = [a for a in args if not a.startswith("-")]
    if not located or len(revs) > 1:
        return "ask", RESET_HARD
    tree = git_out(opts, cwd, ["status", "--porcelain", "--untracked-files=all"], timeout=10)
    if tree is None or tree.strip():
        return "ask", RESET_HARD
    target = revs[0] if revs else "HEAD"
    if git_out(opts, cwd, ["merge-base", "--is-ancestor", "HEAD", target]) is None:
        return "ask", RESET_HARD                  # HEAD holds a commit the target lacks, or git did not answer
    return None


def switch_verdict(args):
    for arg in args:
        if arg == "--":
            break
        name = arg.split("=", 1)[0]
        if name in ("--discard-changes", "--force", "--force-create") or any(c in short_flags(arg) for c in "fC"):
            return "ask", SWITCH
    return None


def worktree_verdict(args):
    if not args or args[0] != "remove":
        return None
    if any(a.split("=", 1)[0] == "--force" or "f" in short_flags(a) for a in args[1:]):
        return "ask", WORKTREE
    return None


def git_verdict(words, cwd, located=True):
    clean = strip_prefix(strip_redirects(words))
    at = next(runs_at(clean, "git"), None)
    if at:
        # behind sudo, xargs or find -exec the hook cannot tell which repo git touches, and xargs
        # adds names from stdin that it never sees
        fed = ["$STDIN"] if os.path.basename(clean[0]) == "xargs" else []
        words, located = clean[at:] + fed, False
    call = git_call(words)
    if call is None or call[1] is None:
        return None
    opts, sub, args = call
    plain = strip_redirects(words)[:1] == ["git"]          # an assignment or a wrapper may pick another repo
    checkable = located and plain and not CONFIG_OPTS.intersection(opts)
    if sub == "commit":
        return commit_verdict(words, args, opts, cwd)
    if sub == "branch":
        return branch_verdict(opts, args, cwd, located and plain)
    if sub == "checkout":
        return checkout_verdict(opts, args, cwd, checkable)
    if sub == "restore":
        return restore_verdict(opts, args, cwd, checkable)
    if sub == "reset":
        return reset_verdict(opts, args, cwd, checkable)
    if sub == "switch":
        return switch_verdict(args)
    if sub == "worktree":
        return worktree_verdict(args)
    return None


# --- commands run directly or behind a launcher -------------------------------------------------

def runs_at(words, name):
    """Yield every index where `name` runs in prefix-stripped `words`: as the command itself, or behind
    sudo, xargs or find -exec. `echo rm` and `find -name rm` only mention it."""
    if not words:
        return
    launcher = os.path.basename(words[0])
    for k, word in enumerate(words):
        if os.path.basename(word) != name or (k and launcher not in LAUNCHERS):
            continue
        if launcher == "find" and words[k - 1] not in FIND_EXEC:
            continue
        yield k


# --- recursive rm -------------------------------------------------------------------------------

def rm_verdict(words):
    words = strip_prefix(words)
    for k in runs_at(words, "rm"):
        for arg in words[k + 1:]:
            if arg in ("--", ";", "+"):
                break
            if arg == "--recursive" or "r" in short_flags(arg) or "R" in short_flags(arg):
                return "ask", RM
    return None


# --- sed with a word boundary -------------------------------------------------------------------

def sed_verdict(words):
    words = strip_prefix(words)
    for k in runs_at(words, "sed"):
        if any(SED_WORD_BOUNDARY.search(arg) for arg in words[k + 1:]):
            return "deny", SED_WB
    return None


# --- mvn | head/tail ----------------------------------------------------------------------------

def mvn_clipped(tokens):
    depth_before, depth = [], 0
    for tok in tokens:
        depth_before.append(depth)
        depth += {"(": 1, ")": -1}.get(tok, 0)
    words = dict(command_words(tokens))
    for i, name in words.items():
        if name not in ("mvn", "mvnw"):
            continue
        own = []
        for tok in tokens[i + 1:]:
            if tok in PIPES or tok in TERMINATORS or tok in ("(", ")"):
                break
            own.append(tok)
        if not any(t in MVN_PHASES or t.endswith(":test") for t in own):
            continue                    # not a build: help:evaluate, dependency:tree
        base, piped = depth_before[i], False
        for j in range(i + 1, len(tokens)):
            tok, d = tokens[j], depth_before[j]
            if tok in TERMINATORS and (d < base or d == base == 0):
                break                   # the build's pipeline is over
            if tok in PIPES and d <= base:
                piped = True
            elif piped and j in words and words[j] in ("head", "tail"):
                return True
    return False


# --- entry --------------------------------------------------------------------------------------

def verdict(command, cwd=None):
    if ZSH_PARAM_FLAG.search(command):
        return "deny", ZSH_FLAG
    try:
        tokens = tokenize(command)
    except ValueError:
        # an apostrophe in a heredoc body breaks shlex: judge the heredoc by the raw lines
        if any(re.search(r"\bgit\b.*\bcommit\b", line) and "<<" in line for line in command.splitlines()):
            return "deny", HEREDOC
        return None
    if mvn_clipped(tokens):
        return "deny", MVN_CLIP
    located = not MOVES_DIR.search(command)               # after a cd the hook's cwd is not the repo
    for words, _ in segments(tokens):
        result = git_verdict(words, cwd, located) or rm_verdict(words) or sed_verdict(words)
        if result:
            return result
    return None


def main():
    payload = json.load(sys.stdin)
    command = payload.get("tool_input", {}).get("command", "")
    if not re.search(r"\b(git|mvnw?|rm|sed)\b", command) and not ZSH_PARAM_FLAG.search(command):
        return
    result = verdict(command, payload.get("cwd"))
    if result:
        json.dump(decision(*result), sys.stdout)


if __name__ == "__main__":
    main()
