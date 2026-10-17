---
name: cockpit-migrate
description: Attach a workspace. Snapshot first. Draft a pack. Wait for go. Then cockpit setup.
---

# Migrate

One path for a new workspace and for replacing an older cockpit. Keep the workspace. Do not copy the old plugin's scripts, hosts, or product names into this one.

1. Read only. Classify the workspace.
2. Snapshot Hermes home before the first write there.
3. `cockpit migrate discover` from the workspace. It records repos, an absolute skills directory (`.cursor/skills` when that directory exists, plus any `SKILL.md` tree inside the workspace), and nothing from the home directory.
4. `cockpit migrate draft` writes `cockpit-pack/`:
   - `agent.home` is the workspace. The coding CLI starts there, so that directory's skills, rules, and MCP config load.
   - `agent.add_dirs` is the parent of the workspace when sibling repositories live there. The ticket checkout is named on the card and is not a replacement for the home.
   - `agent.args` is `--approve-mcps` when `.cursor/mcp.json` exists. Headless runs leave MCP servers unapproved without it. Add any other flags that CLI needs. Do not put secrets in this list.
   - `skills.yaml` `router` is `AGENTS.md` or `CLAUDE.md` when one of those files is in the workspace. The card says to follow that file and names only the skills for the kickoff mode. The router chooses the one extra skill the task needs. A workspace with neither file gets no router, and the kickoff list is the whole procedure.
   - `staging.yaml` `origins`: the app, api, and auth URLs the lanes actually open. The draft leaves `app` empty until you fill it.
   - `egress.yaml` `production_hosts`: one regex per production hostname. Leave staging and the local domain off that list. `terminal_deny`: commands that change the shared runtime and are not already denied by the kernel. Do not deny read-only inspection or the test gate.
   - `repos.yaml` `gates`: the project's own test command for that repo, run from the workspace. A repo with no suite keeps an empty list. At least one repo must have a gate.
5. Stop for go, go with changes, or stop. A secret in the draft aborts and deletes the files just written.
6. On go, write `~/.hermes/cockpit.yaml` at the pack and the workspace, then `cockpit setup`. Setup writes each seat's coding-CLI arguments from `agent.args`, including `--workspace` for the agent home and `--add-dir` for each extra root.
7. `cockpit doctor` must be green. A missing agent home, a missing router file, empty staging, empty production hosts, no repo gate, or an unsealed vault key stops the skill. Lane logins stay in the Hermes vault (`hermes vault add`, browser fill). The file that vault silently depends on is `~/.hermes/vault/vault.key`. `setup` wraps it to a GPG public key (`git config --global user.signingkey` when that public key is on the machine, otherwise the only public key) and writes `~/.hermes/vault/vault.key.gpg` plus `recipient`. No public key prints `vault init pending` and does not fail setup. Several public keys need `cockpit vault init --key <fingerprint>`. The private key is not required to init, to wrap, or to add a login. It is required to unwrap `vault.key` and to read a secret. The Friday export keeps the last four copies under `~/.hermes/backups/vault/` (wrapped key, `vault.json.enc`, entries, fingerprint — never the plaintext `vault.key`). That directory is the Hermes installation, not the workspace, so the workspace commit cannot take a credential. `cockpit vault restore` puts the newest copy back and unwraps when the private key is present. A missing wrap is a red doctor and a fix-watcher Inbox row from that export. Workspace records live in `hermes/`: `qa/<ticket>`, `watch`, `platform`, `chat`, and `outbox`. `setup` moves a legacy root `qa/` and `outbox/` there, and moves a legacy vault backup into `~/.hermes/backups`.
8. `cockpit migrate rollback <snapshot>` restores the snapshot and does not delete `hermes/`.
