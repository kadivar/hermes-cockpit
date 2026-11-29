# Credentials of the agents' own

## Goal

The lanes and cockpit's own calls use a code-host token and a vault key made for agents, held somewhere that is not a
file, in place of your logins. While that store is locked (after a reboot, say) the Inbox has one row with **Unlock**,
and nothing keeps trying.

## The pack lines

```yaml
agent_credentials:
  # put in front of every forge command cockpit runs; it places the token in that command's environment
  forge_command: ["{pack}/bin/with-token"]
  # [name, value] git settings, in order, for cockpit's remote and commit commands and for every seat
  git_config:
    - [credential.helper, ""]                       # drop the helpers your own git config names
    - [credential.helper, "{pack}/bin/git-credential"]
    - [credential.useHttpPath, "true"]
    - [commit.gpgsign, "false"]
    - ["url.https://forge.example.test/org/.insteadOf", "git@forge.example.test:org/"]
  status: ["{pack}/bin/credentials", status]        # exit 0 usable, 3 locked
  unlock: ["{pack}/bin/credentials", unlock]        # starts your unlock and returns
  vault_key: ["{pack}/bin/vault-key"]               # prints the vault's sealing key on a pipe
```

Every key is optional. Without the block, cockpit and its seats use your own git, forge sign-in and vault key.

A command is a list of words. `{pack}` is the pack folder, a first word with a `/` that is not absolute is read from
that folder, and a first word without one is looked up on `PATH`. `cockpit doctor` warns about a program that cannot be
run (`credentials.command-missing`). `git_config` needs git 2.31 or newer: an older git ignores these variables and uses
your own settings.

`git_config` reaches a seat as `GIT_CONFIG_COUNT`, `GIT_CONFIG_KEY_n` and `GIT_CONFIG_VALUE_n` in its `.env`
(`cockpit setup --rerender`), so `seat_config` may not set those names itself. An `insteadOf` pair changes how an SSH
remote is reached by that process only: no repository's configuration is written. A setting that could reopen a push
(`remote.*`, a push address, `core.hooksPath`, `core.sshCommand`, `alias.*`, `include.*`) is refused.

## The script contract

Implemented in `kernel/cockpitlib/agent_credentials.py`.

- **`forge_command`** is run as `<your words> gh ...`. Run the rest with the token in its environment, pass its output
  and exit code through, and never print the token. Cockpit does not read it.
- **A git credential helper** named in `git_config` is git's own protocol. When locked, print `secrets_locked` on
  standard error and `quit=1`, so git stops instead of asking.
- **`status`** exits 0 while usable and 3 while locked. Any other answer is a doctor warning and is not read as locked.
- **`unlock`** is run when you press the row's button, without `COCKPIT_LANE`. It must return within 25 seconds: a
  command that waits for you detaches itself. Its last output line is shown on the row.
- **`vault_key`** prints the key (16 bytes or more) on standard output, which is a pipe. Exit 3 means locked. Its first
  word is the path of a program of its own: no lane, and no editor session outside the lanes, may name it. That rule
  matches the program's file name wherever it appears in a command, so give it a distinctive one and wrap a general
  tool (a password manager's client, say) in it.
- **Say `secrets_locked`** in what a locked command prints. A watcher that failed with that word is not an Inbox row of
  its own.

**Give the token read access to workflow runs and commit statuses** (write on workflow runs for `ci-rerun`). The code
host answers check runs to an app's token only, so with a fine-grained personal access token cockpit reads a commit's
checks from its workflow runs, their jobs and its statuses. A check that another app reports as a check run is then not
visible to cockpit: an approval waits for the workflow jobs and statuses, not for that one. Every workflow run of the
commit counts, and a commit with no workflow run is never green on such a token, whatever its statuses say: a repository
whose checks are commit statuses only cannot be approved with it.

While locked: housekeeping keeps the one row, `outbox.auto` publishes nothing, and `cockpit doctor` warns
(`credentials.locked`).

### The vault

A vault can start out sealed with the pack's key, with no GPG key at all, and one sealed to a GPG public key can be
moved to it once, while the old private key is still on the machine:

```sh
cockpit vault rekey --to-keyring-key
```

See [operations/vault.md](../operations/vault.md#sealed-with-a-key-of-the-packs).

## A copy-paste example

A file stands in for the real store, to try the shape:

```sh
#!/bin/sh
# bin/credentials status | unlock
filled="$HOME/.cache/example-unlocked"
case "$1" in
  status) [ -e "$filled" ] || { echo "secrets_locked" >&2; exit 3; } ;;
  unlock) : > "$filled" && echo "unlocked" ;;
esac
```

## How to test it

```sh
cockpit pack check
cockpit doctor                          # warns credentials.locked while status exits 3
cockpit housekeeping                    # raises the row; the Inbox shows Unlock
cockpit setup --rerender                # the seats' .env carries the git settings
```
