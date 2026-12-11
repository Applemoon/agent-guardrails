# Permissions: the agent never widens its own

**Threat model:** he trusts the code in his repos, but not AI agents, and not himself. Permissions lean
defense-in-depth: a minimal `allow`, a broad `deny` for irreversible and outward-facing actions
(deploy, release, exec), hooks for what a pattern cannot catch. Auto-accepting builds and tests of
trusted repo code is fine; publishing or arbitrary code execution is not.

**Never changed without his explicit «OK» per item:** `settings.json` and `settings.local.json`
(permissions, hooks), the allow-lists of any channel, `--permission-mode`, `--allowedTools` and
`--dangerously-*` in scripts and jobs - the same authority, sideways. So is a plugin in a skills folder
(a folder with `.claude-plugin/`): it loads into every
session with no setting and can answer permission checks. A right I need -> a table «right ->
what for -> risk», then wait per item. A mention in passing is not approval: he should not have to fish
«by the way, I granted myself rights» out of a pile of edits.
