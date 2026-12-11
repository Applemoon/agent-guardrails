#!/usr/bin/env python3
"""Push gate. These pushes must be confirmed by a human, in every permission mode including auto:

- a force push: -f (also inside a cluster like -uf), --force, --force-with-lease,
  --force-if-includes, --mirror, a +refspec;
- a remote delete: -d, --delete, --prune, a :refspec (a bare `:` is the matching refspec and
  deletes nothing).
Long options are caught abbreviated too: git accepts unique prefixes.

Why a hook and not an `ask` rule: a rule matches a command prefix, while the flag can sit anywhere
(`git push origin x -f`, `-uf`, `+x`), and `git push` may be the second half of a compound command.
"""

import json
import os
import re
import sys

from shell_tokens import GIT_OPTS_WITH_ARG, segments, tokenize

FORCE = "A force push rewrites history on the remote - needs an explicit OK"
DELETE = "This push deletes a branch on the remote - needs an explicit OK"
UNPARSED = "Could not parse a command with a push - needs an explicit OK"


def pushes(tokens):
    """Yield the arguments of every `git push`. Any word named git counts, not only the command
    word, so `sudo git push -f` is caught as well."""
    for words, _ in segments(tokens):
        for i, word in enumerate(words):
            if os.path.basename(word) != "git":
                continue
            j = i + 1
            while j < len(words) and words[j].startswith("-"):
                j += 2 if words[j] in GIT_OPTS_WITH_ARG else 1
            if j < len(words) and words[j] == "push":
                yield words[j + 1:]
            break


def matches_option(arg, short, long_names):
    if arg.startswith("--"):
        name = arg[2:].split("=", 1)[0]
        return bool(name) and any(full.startswith(name) for full in long_names)
    return bool(re.fullmatch(rf"-[A-Za-z0-9]*{short}[A-Za-z0-9]*", arg))


def is_force(arg):
    return arg.startswith("+") or matches_option(arg, "f", ("force", "force-with-lease", "force-if-includes", "mirror"))


def is_delete(arg):
    return (arg.startswith(":") and arg != ":") or matches_option(arg, "d", ("delete", "prune"))


def reason_to_ask(command):
    try:
        tokens = tokenize(command)
    except ValueError:
        # Unbalanced quotes: can't parse, so fail closed on anything push-like.
        return UNPARSED if "push" in command else None
    args = [arg for push in pushes(tokens) for arg in push]
    if any(is_force(arg) for arg in args):
        return FORCE
    if any(is_delete(arg) for arg in args):
        return DELETE
    return None


def main():
    payload = json.load(sys.stdin)
    reason = reason_to_ask(payload.get("tool_input", {}).get("command", ""))
    if reason:
        json.dump({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "ask",
                "permissionDecisionReason": reason,
            }
        }, sys.stdout)


if __name__ == "__main__":
    main()
