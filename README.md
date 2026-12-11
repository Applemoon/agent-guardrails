# agent-guardrails

What keeps my Claude Code agent from doing things I can't undo. Two hooks check every Bash command before it runs, and a few rules, agents and skills cover what a hook can't judge.

The quick way: give this repo to your Claude Code and ask it to set it up.

I don't trust the agent with anything irreversible, and I don't fully trust myself either. So permissions are narrow, and whatever a permission pattern can't catch goes into a hook.

## Hooks

A permission pattern matches the start of a command. A dangerous flag can sit anywhere, and the command can be the second half of `a && b`. So the hooks parse the command instead. They only ask or deny, never allow.

`destructive-push-gate.py` asks me before

- a force push, in any spelling (`-f`, `-uf`, `--force-with-lease`, `+branch`)
- deleting a branch on the remote

`bash-policy-gate.py` asks me before

- local git commands that can lose work (`branch -D` of unmerged work, `checkout` or `restore` over uncommitted files, `reset --hard`, `switch -f`, `worktree remove -f`)
- a recursive `rm`

and denies, with a hint on the right form,

- a `git commit` without explicit paths, or with a heredoc
- a `mvn` build piped into `head` or `tail`, where a failed build looks green
- word boundaries in macOS `sed`, which silently match nothing
- zsh parameter flags like `${(f)...}`, which Claude Code can't parse

The hooks read the command text. They catch mistakes, not an adversary: a script that runs `git push -f` inside gets through.

## Rules, agents, skills

| Path | What it is for |
| --- | --- |
| `rules/before-recommending.md` | build the case where a recommendation fails before giving it |
| `rules/second-hand-is-a-hypothesis.md` | check a claim at its source before repeating it |
| `rules/permissions.md` | the agent never widens its own permissions |
| `rules/secrets.md` | where secrets live and how not to leak them |
| `rules/create-before-delete.md` | make the replacement before removing the original |
| `agents/checker.md` | checks a draft against its sources |
| `agents/trickster.md` | attacks the premises of a plan before anything is built |
| `agents/researcher.md` | web research on a cheaper model, returns facts with sources and a checked or not status |
| `skills/grill-me/` | questions me about a plan until nothing is left open |
| `skills/tracer-bullet/` | build the thinnest path through all parts first |

In the rules and agents "he" is me and "I" is the agent, because the agent is their reader. `grill-me` is written the other way round, as my request to the agent.

## Setup

You need git 2.28 or later, Python 3.9 or later and Claude Code 2.1.295 or later. Written on macOS with zsh.

```sh
git clone https://github.com/Applemoon/agent-guardrails ~/.claude/agent-guardrails
```

Merge the hooks into `~/.claude/settings.json`. `onFailure` makes a broken hook block the command instead of letting it through.

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [
          { "type": "command", "command": "python3 ~/.claude/agent-guardrails/hooks/destructive-push-gate.py", "onFailure": "block" },
          { "type": "command", "command": "python3 ~/.claude/agent-guardrails/hooks/bash-policy-gate.py", "onFailure": "block" }
        ]
      }
    ]
  }
}
```

Copy what you want from the rest:

```sh
cd ~/.claude/agent-guardrails
mkdir -p ~/.claude/rules ~/.claude/agents ~/.claude/skills
cp rules/*.md ~/.claude/rules/
cp agents/*.md ~/.claude/agents/
cp -R skills/* ~/.claude/skills/
```

`cp` overwrites files with the same name. The agents pin a Claude model in their header, change `model:` if you want another one.

## Tests

```sh
python3 hooks/test_destructive_push_gate.py
python3 hooks/test_bash_policy_gate.py
```

## License

[MIT](LICENSE)
