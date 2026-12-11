# Secrets

Secrets never go into a repo, the dotfiles included: when `~/.zshrc` is a symlink into a public
dotfiles repo, a token there is published. They live only in the unsynced `~/.zshrc.local`
(chmod 600); the repo holds just the hook `[[ -f ~/.zshrc.local ]] && source ~/.zshrc.local`, and
configs reference them via `${VAR}`.

- **`~/.zshrc.local` guards against publishing, not against me.** Its exports reach the terminal
  that launched Claude Code, and my Bash inherits them (`env` lists every token); the
  permission rule `deny: Read(~/.zshrc.local)`, if you set one, closes only the Read tool. A secret that must stay out of my reach goes
  into the Keychain instead, created with `-T ""` (`security add-generic-password -s <name> -T "" -w`,
  run by him in his own terminal): per `man security` no program is then trusted, so every read
  raises a macOS dialog, and the program reads it at its own launch with
  `security find-generic-password -s <name> -w`.
- **Looking for a secret, print `file:line` only, never the line** (`grep -rn … | cut -d: -f1,2`): a
  mask built for one syntax misses another.
- **No secret on a command line**, an error echoes it: a curl header goes via
  `-K <(printf 'header = "X: %s"\n' "$T")`.
