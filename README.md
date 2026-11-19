# Cockpit

| Word | Meaning |
|---|---|
| **Pack** | The files in a workspace that name repos, skills, providers, and slots. The plugin never contains them. |
| **Workspace** | The directory the pack and the records live in (`outbox/`, `qa/`). |
| **Lane** | One Hermes profile with a role: intake, worker, tester, reviewer, analyst, gatekeeper, or the concierge. A lane does one kind of work and cannot publish. |
| **Seat** | One running copy of a lane. Three reviewer seats are three profiles. The least loaded seat gets the next card. |
| **Role** | The job a seat does. The pack assigns each role a provider. Two roles may use two providers. |
| **Provider** | A model endpoint Hermes already knows, plus a model id. Opaque strings. The page never prints a vendor name. |
| **Coding tool** | The process a worker starts inside a worktree to edit files. Configured by the pack as an argv. It is not a lane and not assumed to be any one product. |
| **Workflow** | The path a ticket is on: intake, test, review, rework, dependency batch, pull-request watch, or CI watch. The board pill and the Tickets column show it. |
| **Ticket** | The human's unit of work. A key such as `TASK-100`. One plan file, one worktree set, one slot. |
| **Card** | One lane's assignment on the board, inside a ticket. |
| **Kickoff** | How a ticket enters: the human starts intake, a test, a review, a question, a rework, or a dependency batch. Intake always waits for `go`. |
| **Intent** | A file that describes one outward act (push, pull request, comment, tracker write). A lane writes it. Nothing happens until it is endorsed and the human publishes it. |
| **Outbox** | The folder of intents. Also the page that shows them. |
| **Gate** | The rule that an intent leaves only after the gatekeeper endorses it and the human clicks publish. |
| **Endorse** | The gatekeeper's pass. It is not publish. |
| **Publish** | The human's click. `cockpit publish` runs as the human and reads the result back. |
| **Slot** | An isolated runtime for one ticket. Owner is `free`, `human`, or `lane:<profile>`. A pack may have zero slots. |
| **Worktree** | The ticket's checkout of a repo. Lanes cannot push from it. |
| **Plan** | `qa/<ticket>/plan.md`. Intake writes it at `go`. Every later lane appends a section. |
| **Skill** | A `SKILL.md` the human already has, anywhere on the machine. The pack stores absolute paths. The plugin does not copy them. |
| **Watcher** | A scheduled script with no model (CI, pull requests, state commit). A failure is an Inbox row. |
| **Concierge** | The default Hermes profile. It runs `cockpit` for the human and never publishes. |
| **Setup** | One idempotent command that creates every seat, the board, the crons, and the gateway. Right after install it is `~/.hermes/plugins/cockpit/bin/cockpit setup`. |

Nothing leaves the machine without a gatekeeper endorsement and a human click. Lanes may read through the human's existing logins. An approvals deny-list survives unattended mode. A fail-closed hook blocks pushes and forge writes. The outbox is the only door.

## Install

The repository is private. An account that can read it installs the git URL:

```sh
hermes plugins install https://github.com/kadivar/hermes-cockpit
```

That command does not edit your shell and does not put `cockpit` on `PATH`. After it finishes, the program is this file:

```sh
~/.hermes/plugins/cockpit/bin/cockpit
```

If that host's `python3` has no PyYAML (macOS ships one without it, and Hermes cron runs with a bare PATH), give the plugin its own interpreter once: `cd ~/.hermes/plugins/cockpit && python3 -m venv .venv && .venv/bin/pip install -e .`. `cockpit`, its crons and the egress hook re-exec on that venv when it is there.

Enable **cockpit** in Hermes (`plugins.enabled`). In Desktop, Capabilities → Plugins → Rescan → switch Cockpit on. The web dashboard is a separate surface: refresh `hermes dashboard` and open the **Cockpit** tab. That tab comes from `dashboard/manifest.json`, not from the Desktop switch.

Attach a workspace with one migration, then setup. From that workspace:

```sh
~/.hermes/plugins/cockpit/bin/cockpit migrate discover
~/.hermes/plugins/cockpit/bin/cockpit migrate draft
```

`discover` is read-only. `draft` writes `cockpit-pack/` next to the workspace files. It sets `agent.home` to that workspace, `agent.add_dirs` to the parent that holds sibling repositories, and `skills.router` when `AGENTS.md` or `CLAUDE.md` is present. When `.cursor/mcp.json` exists it adds `--approve-mcps` to `agent.args`, because a headless coding CLI leaves MCP servers unapproved until that flag is set. Fill `staging.yaml` origins, `egress.yaml` production hosts and terminal denies, and `repos.yaml` gates. Then:

```sh
~/.hermes/plugins/cockpit/bin/cockpit setup
~/.hermes/plugins/cockpit/bin/cockpit doctor
```

Replacing an older cockpit is the same call. Keep the workspace. Do not copy the old plugin's scripts or product hosts into this one. `setup` creates the seats, points each coding CLI at `agent.home`, and passes `agent.args`. The ticket checkout is named on the card and stays beside that home, so the lane edits the ticket and still loads the skills, rules, and MCP config that live in the home. `skills.router` is a file in that home. The card tells the lane to follow it and names only the skills for this kickoff mode. The router picks the one extra skill the task needs. A pack with no router and no `agent` block behaves as before: the kickoff list is the whole procedure, and the coding CLI starts in whatever directory the seat process uses.

A red `doctor` means the agent home or the skill router file is missing, staging or egress is empty, a repo has no gate, or the vault key is not sealed. Fix the pack, or run `cockpit vault init`, then `doctor` again. `cockpit migrate rollback <snapshot>` restores the Hermes snapshot and does not delete `hermes/`.

**A newer Hermes.** Cockpit rides on Hermes's hooks, and it was checked against named Hermes minors (`doctor.HERMES_VERIFIED`). A Hermes older than those, another major, or one whose version cannot be read is a red `doctor`. A newer minor is asked instead of refused: doctor runs a small read-only helper inside Hermes's own interpreter (30 seconds at most) and compares what it offers with the shapes recorded in `tests/contract/hermes-hooks.json`: the three hooks cockpit registers still exist, the payload schema is the same, a tool call is still dispatched to `pre_tool_call` with every recorded keyword, a block with a message is still honoured, and a shell hook's block is still read. All of it matches: `doctor` stays green and prints one `note:` line saying the version was accepted on a live probe, and that the board, delegation and config shapes were not probed. Anything differs, or the probe cannot run (no contract file in the install, no answer from Hermes): the version is a red `doctor` as before, with a `note:` line saying why.

### Moving off an earlier pipeline

A pack that replaces another pipeline carries `migrate.yaml` beside `pack.yaml`: the legacy profiles, plugins, crons,
shell hooks, root soul blocks, `.env` and config keys to retire, the record folders to move (and convert), the board
cards to rewrite or map to a flow, the slot bindings to carry over, and the adopter's exporters (logins as neutral JSON
lines on a pipe). The engine knows none of those names.

```sh
cockpit migrate plan       # what would change, with counts; exporters only count, no secret is read
cockpit migrate apply      # refused while this home's Hermes gateway runs or a card runs; snapshot first, then a journal
cockpit migrate verify     # the cutover gate: one line per check, with its evidence; exit 1 on any FAIL
cockpit migrate rollback <stamp>   # the snapshot back; record moves reversed (git mv inside one repository)
```

`cockpit vault import` reads the same JSON lines on stdin and keeps a login the seat store already holds.

Intents move with their folder and are converted in place: cockpit's fields stay, an earlier pipeline's names for the summary and the risk are mapped, and anything else waits under `legacy`. A file beside an intent that is not one (a kept comment body) is left alone. An intent of a type cockpit lacks becomes an `infra-note` under its own number: open, it is held for the human with the reason; published or dropped, it keeps its status as history.

`tests/real/run-all.sh` runs cockpit against the installed Hermes on fresh temporary homes for both fixture packs.

Records for this workspace live in one directory, `hermes/`, so the workspace root stays the pack and the project files:

| Directory | What it holds |
|---|---|
| `hermes/qa/<ticket>/` | plan, human notes, session, halt, pull-request notes |
| `hermes/watch/` | watcher heartbeats the Inbox reads |
| `hermes/platform/` | map, merged-PR census, bumps, CI and PR summaries, standup |
| `hermes/chat/` | lane chat transcripts |
| `hermes/outbox/` | intents |

`~/.hermes` is the installation (seats, crons, the vault). Records from an older pipeline are moved in by the migration, not by setup.

Lane logins live in the Hermes vault (`hermes vault add`). The browser fill reads that vault. The file it cannot lose is `~/.hermes/vault/vault.key`. `vault.json.enc` is useless without it. Cockpit does not put that plaintext key in git. It wraps a copy to a GPG **public** key as `~/.hermes/vault/vault.key.gpg`. The matching **private** key is only for unwrap and restore. Init, a later wrap, and `cockpit vault put` encrypt with the public key and do not ask for the private key.

`setup` seals when this machine has one public key, or when `git config --global user.signingkey` names one of them. It does not invent a key. No public key prints `vault init pending` and setup continues. Several public keys need an explicit fingerprint. Import the public key (the private key can stay offline), then:

```sh
cockpit vault init --key <fingerprint>
```

The same fingerprint a second time does nothing, except to wrap `vault.key` when Hermes has created or replaced it since the last wrap. A different fingerprint re-wraps. `doctor` is red, and the Friday `export` cron posts a fix-watcher Inbox row, when a public key or a vault file is present and the wrap is missing. That is the reminder before a deleted `vault.key` becomes unrecoverable.

The Friday export (`cockpit export --keep 4`) copies `vault.key.gpg`, `vault.json.enc`, the login entries, and `recipient` into `~/.hermes/backups/vault/<stamp>/`. That directory is outside the workspace, so `workspace-watch` cannot commit a credential. The export never copies the plaintext `vault.key`. Each stamp includes `RESTORE.txt`. Restore the newest stamp, and unwrap when the private key is on this machine:

```sh
cockpit vault restore
```

Passwords are not written into the workspace. `cockpit vault list` prints origin and email and never the secret. The agent sees those two fields. Reading a stored secret, or unwrapping `vault.key`, needs the private key.

### The Vault page

The Desktop's **Vault** tab, before Settings, is the human's credential manager over the same store.

- **Vaults.** A vault is a folder under `~/.hermes/vault/scopes/`. The pack's `login_scope` (the lane logins, copied to the seats that own or read them) and `privileged_scope` (human only) are built in. Any other vault is the human's own: create, rename and delete it freely. Its logins never reach a seat, and the lookups the lanes use never read it.
- **Records.** A record is a login (URL, username, password, an optional 2FA key), an API key, or a secure note. Each has a title, tags and notes.
  - A changed secret keeps the last 10 it replaced.
  - Each vault keeps a plaintext `index.json` of what its records are, never a value, so the list opens without the private key.
  - A value leaves only through Show or Copy (`POST /vault-reveal`, human only) and hides again after 30 seconds.
  - `vault/audit.log` records every reveal and change, without the value.
- **Deletes.** A deleted record's file becomes a sealed tombstone, so file numbers stay dense for any kernel that counts them.
- **Unknown fields.** A field an older kernel wrote (a `label`, say) is kept through every rewrite.
- **Older single-file store.** Logins still in `cockpit-vault.json.gpg` move into the vaults with **Re-read vault** (`cockpit vault reindex`).

**The key never prompts on its own.** Every read the page makes runs with `--pinentry-mode error`. It reads a file by itself only when the key opens with nobody at the keyboard: no passphrase, or one gpg-agent already caches. The older paths the lanes use are unchanged.

- **Passphrase key.** **Unlock** hands the passphrase to gpg once over loopback, and gpg-agent caches it for its own `default-cache-ttl` / `max-cache-ttl`. Cockpit stores nothing. **Lock** clears the cache. In a terminal, `cockpit vault unlock` lets gpg-agent's own pinentry ask instead (pinentry-mac, for one). Use that when the agent refuses loopback (`no-allow-loopback-pinentry`).
- **Security key.** It is never used in the background. **Enter PIN** verifies the PIN once, and Show, Edit, Move or Re-read may each wait up to 45 seconds for its touch. **Lock** resets the card.
- **No private key on this machine.** The list, adding and deleting still work. Show and Edit say why they cannot.

`cockpit vault status | unlock | lock | scopes | rm <origin> <email> | reindex` cover the same from a terminal.

**The lanes' own reads never prompt either.** Some reads happen without anyone asking: secret masking on a lane's tool call, the demo and session cards' 20-second refresh, the housekeeping seat audit and lend returns, account renewal, and upload scanning.

- When the key would ask for a passphrase, or is on a security key, those reads are skipped and the caller sees "locked" at once. Masking keeps the secrets it learned when each was stored. The demo card falls back to the seat stores. Housekeeping reports the step as locked, not failed.
- A key without a passphrase, or one gpg-agent already caches, reads as before (`--pinentry-mode error` only stops a prompt that cannot be answered).
- Acts a human starts may let gpg-agent ask: saving a staging login, Approve on a privileged lend, New password on the demo card, and any `cockpit` command typed at a terminal (not one run by a lane or a cron).

Or point `~/.hermes/cockpit.yaml` at a pack you already checked. Then run setup by the path above, from any directory:

```sh
~/.hermes/plugins/cockpit/bin/cockpit setup
```

`setup` creates every seat, the board, and the gateway. It registers each watcher as a Hermes cron job (`hermes cron list`), records the egress hook on the shell-hook allowlist, and restarts the gateway when that service is already running so the gateway loads both. It also links that same program to `~/.hermes/bin/cockpit`. Every seat loads the plugin, so it reaches cockpit's own skills by Hermes's plugin names (`cockpit:outbox`, `cockpit:platform-map`, …); a pack's skills.yaml names them that way, and a bare name is always the pack's own skill. It still does not change `PATH`. Add that directory yourself when you want the short name:

```sh
export PATH="$HOME/.hermes/bin:$PATH"
```

Put that line in your shell startup file if you want it in new terminals. After that, `cockpit setup` is the same command. Run it again after a seat change. It does not remove a profile.

The Platform page reads `platform/map.yaml` next to the pack. That file is what a person can do, grouped into areas and features, with code anchors that may span several repositories. The `platform-map` skill (`cockpit:platform-map`) writes it. Then `cockpit map build` compiles it and `cockpit map check` reports anchors that match nothing.

`staging.yaml` lists the app, api, and auth origins the lanes open. `egress.yaml` `production_hosts` are regexes the tool hook blocks; the local and staging domains stay off that list. `role_deny.<kind>` are regexes refused to one seat kind; `git_deny.<kind>` lists the git verbs that kind may not run (`commit`, `push`, `checkout -b`), judged on the command's argv — options before the verb are skipped, `merge-base` is not `merge`, and `tag`/`branch` alone mean their moving forms; git aliases are not resolved. `repos.yaml` `gates` are the test commands for each repo, run from the workspace by `cockpit gate`. `doctor` fails when the production list is empty, staging has no origins, or no repo has a gate. `cockpit worktree add <ticket> [repo] [--from <ref>]` makes the ticket's checkout of a repo, `wt/<ticket>/<repo>` on the branch `<branch_prefix>/<ticket>`: the repo's own checkout is never switched. `runtime` is `worktree` or absent, which means the same; `cockpit pack check` refuses a pack that still names the runtime that was removed, the `worker_branch_prefixes` key, or `egress.yaml` `card_repos_only`. `cockpit pack effective [--json] [--sources]` prints every setting of the bound pack with the value in force (with `--sources`, whether the pack set it, a default filled it in, or a Settings save overlaid it); the same pack prints the same text on any machine, so two kernel versions can be compared. `cockpit pack explain <key> [--json]` gives one key's value, source and meaning.

A worker edits its ticket's worktrees, `wt/<ticket>/<repo>`, and its `write_roots`; a repo's own checkout is never a worker's to edit, whatever branch it is on. A plugin card started through `cockpitlib.api.start_card` records the `repos` the plugin passes; without them it records none. The fence judges the write targets it can see: shell redirects, `cp`/`mv`/`sed -i`-style targets, and the write tools (`write_file`, `patch`, …). It does not see a `git -C <other repo> commit`, or a write made from inside `execute_code`, so it narrows a worker's reach rather than sealing it.

This plugin runs `git`, the forge CLI, and the pack's slot provider. It reads and writes the bound workspace's `outbox/` and `qa/`. It does not phone home. Tracker credentials stay in Hermes's secret scope. Forge writes happen only when the human publishes.

## The browser model

Every lane drives Hermes's built-in browser (Hermes 0.23's core `browser` toolset: `browser_exec` with its helpers `new_tab`, `goto_url`, `fill_input`, `js`, `capture_screenshot`; `browser_vault`; `browser_cdp`; `browser_dialog`). The 0.22 tools (`browser_navigate`, `browser_snapshot`, `browser_click`, `browser_type`, `browser_vision`, `browser_console`) left core in 0.23 and no soul names them; the fence still reads their inputs, for a seat on 0.22 or on the camofox plugin. Under `lanes.browser_session` a lane's `browser_exec` must pass `session: "<lane>-<ticket>"`. Sign-in is `new_tab` to the login page, the email typed with `fill_input`, `browser_vault fill` with the handle, then the signed-in identity confirmed in the page.

The external browser (a Chrome on its DevTools port: the human's own, `human_browser_port`, or the agents' own-CDP Chrome, driven through a Chrome DevTools MCP server) is one option of a **test kickoff**, and only of it: the Kick off page shows the checkbox on the Test flow, `POST /kickoff` and `kickoff.start` refuse `chrome` on every other mode and on `policy="release"`. A test kickoff started with it lends the browser for `shared_chrome_hours`, says `browser lent for <n>h` and `browser: external` on its card, and records `browser: external` in `watch/cards.json`. The fence then refuses every `mcp__chrome*__` tool (whatever the pack named the server: `chrome`, `chrome-devtools`) and every reach of the human browser port on a lane card that is not that card: a tester card inside a dev or another flow, any card of another flow, and every supervisor card (scope `release`, or `policy: release` in its body) run on the built-in browser. The human's own sessions are not fenced. A pack with no Chrome MCP server and no `human_browser_port` sees no change.

What cockpit knows about a card (`cockpitlib.browsercard.facts`): the kind it recorded (`test`, `test-kickoff`, `tester`, a plugin's kind), the ticket, the scope (`release` for a supervisor card), and the browser choice: `browser: external` in `watch/cards.json`, or `browser lent for` / `browser: external` in the body the kickoff wrote. A comment never counts (a lane can write one). The plan card a test kickoff posts records the run card it was posted from (`run_card`) and is external only while that run card is open and external, never because an older test card of the ticket was.

## Failure videos: `cockpit record`

On a test kickoff card a failed scenario gets one reproduction video:

```sh
cockpit record start --session tester-1-TASK-100 \
  --out hermes/qa/TASK-100/test_run_001/evidences/videos/s3-save-button-repro.mp4 \
  [--record-id "survey 4711"] [--on-screen "the saved survey, editor open"] [--max-seconds 180] [--url-contains /editor]
cockpit record stop --session tester-1-TASK-100      # encodes, checks it plays, appends README.md; JSON out
cockpit record status [--session tester-1-TASK-100]
```

`start` finds the session's browser: the local Chromium Hermes 0.23 launched for that `browser_exec` session (its `DevToolsActivePort` under the seat's `cache/browser/chromium/`), else the seat's `browser.cdp_url`; on an external-option card, the external browser's port. It picks the page (`--url-contains`, else the most recent real tab), and a detached recorder keeps `Page.startScreencast` frames (a screenshot when the tab paints nothing for a second) under `watch/record/` until `stop` or the time cap (5–600 s). `stop` encodes them with ffmpeg to H.264 `.mp4` (yuv420p, `+faststart`, a constant 8 fps by holding each frame until the next), keeps the file only when ffprobe reads h264/yuv420p/8 fps with a duration and a full decode has no error, and appends a section to `evidences/videos/README.md` (scenario, test record, what was on screen at start, tab, duration). `--record-id` and `--on-screen` are recommended, not required: a clip without them says `(not given)` on those lines. The file is `qa/<ticket>/<run>/evidences/videos/<scenario>-<slug>-repro.mp4` in a run folder of the card's own ticket; a taken name becomes `-take2`, `-take3`, never overwritten. A lane records only on a test kickoff card (`<ticket>: test` or its plan card) and only its own session (exactly `<lane>-<ticket>` of its card: `tester-1-TASK-1` is not `tester`'s); on an external-option card only while the kickoff's loan for the ticket runs; a tester card inside another flow and every supervisor card are refused. The hourly slot-gc stops the recorder of a card that ended and removes its `watch/record/<session>.frames`, and any frames folder older than a day. Arguments holding a stored secret are refused. The standard (one clip per Fail, a new test record per clip named `QA <TICKET> run NNN · #<scenario> · clip`) is in `souls/tester.md`.

The video is mandatory on a test kickoff's run card (kind `test`; not its plan card, not a `<ticket>: tester` phase inside a dev flow, never a supervisor card). The lane's `kanban_complete` is refused (the card stays with its lane) until every Fail row of the run's `test-results.md` (the newest run folder with results) has a file in `<run>/evidences/videos/` named for its scenario (`<n>-…` or `s<n>-…`, `.mp4`, or a legacy `.mov`) that plays: `cockpit record`'s own check (h264/yuv420p/8 fps and a full decode; a `.mov` needs any video stream with a duration that decodes), cached by mtime and size in `watch/record-playable.json`. The refusal names the rows and the `cockpit record start`/`stop` lines. The human's go on the run's review is refused the same way (`3·video`), and with `testflow.send_back` housekeeping sends the card back to record. A run without a Fail row needs no video. When `cockpit record` itself refused (the loan expired, no browser target), the lane writes `video: not possible — <reason>` in that row's note; the card then closes only after it blocked with `no failure video for row N (<reason>): …` (a row on the Inbox) and the human answered go.

## Stale worktrees

Every ticket keeps its checkouts under `wt/<ticket>/<repo>` until something removes them, and a finished sprint leaves tens of gigabytes behind. `cockpit worktree gc [--days 14] [--dry-run]` is one pass over them: a ticket folder goes only when every gate passes, and each gate names itself as the reason the folder stays — nothing under it was touched for the period (node_modules, vendor and .git aside), no commit that recent, no slot holds the ticket, no open card names it, no process runs inside it, every checkout is clean and its commits are on a remote. Branches stay. The Settings page has the same pass as a switch, **Remove stale worktrees** (`worktree_gc: {enabled, days}`, off by default; a pack may set the start state): on, housekeeping runs it once a day and the page shows the last pass. Preview and Run now on that page, and the command, run it by hand whatever the switch says.

## Updating cockpit

Hermes's own `plugins update` runs its security scan on every update, and a kernel built on subprocess reads as "caution" there with no way to accept it short of turning scanning off for every plugin. Cockpit therefore updates itself, from the Settings page or the shell:

```sh
cockpit update            # what is installed, and what the last check saw
cockpit update check      # git fetch origin; how many commits the checkout is behind (housekeeping does this hourly)
cockpit update apply      # fast-forward; the kernel's dependencies when pyproject changed; no stale bytecode;
                          # the Desktop bundle time when the UI changed; Hermes's install record; a gateway restart;
                          # then, on stderr, the one line left to you
cockpit update apply --to <commit>   # the same, stopping at that commit instead of the repository's head
cockpit update rollback              # back to the commit the last update came from; then what follows an update
cockpit update rollback --to <commit>   # back to that commit, when it is behind the installed one
```

The Settings page shows the installed commit, the repository's state and two buttons, Check now and Update now; the Inbox carries a row while the repository is ahead. A checkout with local edits is refused. After an update the gateway restarts by itself (it drains running jobs first). What is left to you comes as one line for this machine's shell, from `cockpit update apply` (its last lines) and from the Settings page and the Inbox row after Update now, with a copy button: the plugin's launcher by its real path (`~/.hermes/bin/cockpit` where setup linked it, the checkout's `bin/cockpit` otherwise, `py -3 "…\bin\cockpit"` on Windows), then `setup --rerender` (the seats on the new kernel), `doctor`, and the Desktop started again when its UI changed (on macOS a command; elsewhere the line ends on a reminder). The steps are joined with `&&`, so the line stops at the first failure.

`--to` takes a hash, a tag or any name git resolves. The commit must lie on the repository's line between the installed commit and its head: one that origin does not have, or one behind the checkout, is refused with the reason. It passes the same pre-flight, and afterwards the page and the Inbox row count what is still ahead.

**Rolling back.** An update records the commit it came from, and `cockpit update rollback` moves the checkout back to it (`git checkout -B` of the same branch, so the branch still follows origin); `--to` names another commit, which must be behind the installed one on the checkout's own history. A checkout with local edits is refused. A release that older code cannot follow (a record format, say) carries a tracked file `UPDATE-FLOOR` at its root whose first line is a commit: from then on a rollback goes no further back than that commit, and a floor file that names no commit refuses every rollback. The older code meets the live pack first: its own `pack check` must pass, as before an update (the comparison of effective values is left out, since going back changes them on purpose). Then the same steps follow as after an update: dependencies, bytecode, the Desktop bundle, Hermes's record, the gateway restart, the one line left to you. A rollback forgets where the last update came from, so a second one names its commit. Afterwards the record keeps what was left: the page and the Inbox row still count those commits as ahead, and say they follow a rollback, until the checkout is brought forward again.

**The pre-flight.** A pack that fails to load stops every lane, so an update is checked against the live pack before the checkout moves. `apply` exports the incoming commit to a temporary folder (always removed), runs that commit's own `bin/cockpit pack check` there against the bound pack, and refuses the update with the check's last line when it fails; the checkout stays where it was. When both the incoming commit and the installed kernel have `cockpit pack effective --json`, the two answers are compared and any value that differs refuses the update, unless the incoming tree lists the key under `effective_changes` in `UPDATE-CHANGES.json` (a key covers what is under it); declared changes are printed. No flag skips it. An installation with no workspace bound has no live pack: it updates and says the pre-flight was skipped. The check runs on the plugin's present environment, so a commit that needs a new dependency to load the pack is refused until that dependency is installed; the refusal says so when `pyproject.toml` changes with it.

## The kernel as data

A tool beside cockpit (a pack's own tests, a plugin, a script) should not read cockpit's source to learn what it offers. `cockpit describe --json` prints it: `api_version` and `api_min_supported`, `version`, every verb with its `flags`, `zero_args`, `self_parsed` and one `example`, the older verb names still accepted, the intent types and the other names each is accepted under, the kickoff modes and their older names, the card kinds, the `marks` a lane is told to write (the privileged-login block, the 2FA block, the tester's review request, the block that closes a run without a failure video), the roles and the seat kinds. Every value comes from the table the kernel runs on. It reads no workspace and no pack, so it answers on a machine that has neither, and it shows cockpit's own modes and kinds, not what a pack or a plugin adds. The top-level shape is pinned in `tests/contract/describe.json`: keys are added, never removed or retyped.

## The chat, the IDE and the pages

The Desktop loads `desktop/plugin.js`, a bundle of `desktop/src` built with `npm run build` in `desktop/` and committed; a change under `desktop/src` reaches the Desktop only through that bundle (a test rebuilds it and compares). The Desktop copies the bundle when `plugin.js` is newer than its copy and loads the copy at start; `cockpit setup` bumps the file when a source beside it is newer, `cockpit doctor` names a stale copy.

A repo with `watched: false` in repos.yaml stays a repo a ticket can check out, but the base-branch change scan and the bump scan leave it out (a personal tool, a repo whose forge home is not the pack's). `shipped: false` keeps a repo out of the advisories only.

The Chat button runs `providers.chat.command` when the pack names one, in the ticket's checkout (the pack's `agent.home`) or, for the personal chat, in the workspace. Without it, a ticket chat runs `providers.coding.command` with its print-mode flags removed (`-p`, `--print`, `--max-turns`, `--output-format`), and the personal chat is the human's shell. `COCKPIT_CHAT_ARGV` overrides both.

```yaml
providers:
  chat:
    command: [claude, --session-id, "{session}"]                               # a new session; cockpit names the session
    resume: [claude, --resume, "{session}"]                                    # the session whose transcript exists
    fork: [claude, --resume, "{source}", --fork-session, --session-id, "{session}"]   # a ticket chat started from a lane's run
    session_glob: "/Users/me/.claude/projects/*/{session}.jsonl"               # where the tool keeps a session's transcript
ide:
  command: [bin/ide, open, "{ticket}"]        # the Open IDE button on a ticket; a relative first word is a file in the pack folder
  file_command: [bin/ide, file, "{path}"]     # a file link in a pane; {workspace} and {root} are filled in too
```

`resume`, `fork` and `session_glob` are optional: with them a chat reopens on its own session (the personal chat keeps one session; a ticket chat keeps one per ticket until the flow ends), and a ticket chat without a session yet starts from the lane's latest run. The Desktop shows the chat in a real terminal.

Open IDE records the request in `platform/ide-<ticket>.json` and runs `ide.command` detached; without the key it only records. `cockpit ide open <ticket> [--file <path>]` and `cockpit ide file <path>` do the same from a shell.

An intent's pane is its list row plus what leaves (the drafted files, markdown and tracker documents rendered), its receipt log lines and a Brief in four fields: what leaves, why, what was checked, what it touches (a push counts its commits and files from the checkout when the intent did not record them). The pane's diff reads the checkout: the push against the base branch, against origin (what a force push drops, marked replaced, rewritten or lost), the pair's real change after a rebase step, or the rebase itself. The demo card's staging login reads cockpit's vault when this machine can open it, else the seat store that holds the login. The standup draft lists, per ticket: testings, developments (opened PRs, merged), PR reviews, dependency bumps, tickets created, closed, and what waits on colleagues; the channel gets its own format. The note is on by default; `standup_enabled: false` in the pack turns it off: setup removes its cron job, the draft command refuses, and the Inbox shows no standup row.

The Platform page's node badges count the changes of the chosen window (`/platform?days=`) that touch each node and how many are unread; an area carries its features' numbers. The Board shows every open card and the done ones of the last two days (`/board?include_done_days=`). A card's Brief is the newest comment's `Brief` heading, else the card's, else the ticket plan's (a `## Brief` section, or a `### Brief` nested under a heading that names the ticket). The QA page reads `qa/<ticket>/test_run_NNN/test-results.md` (a Summary table with a verdict column) and the `evidences/` folder. The Usage page reads every seat's `state.db` and the coding tool's transcripts named by `providers.coding.transcript_glob`, booked per day; `{ticket}` in that glob is how a transcript is tied to its ticket.

**Plan usage and pace.** The budget gate reads each lane provider's plan windows through Hermes's usage readers. For a subscription provider (`claude-subscription-*`, `claude-code*`, `claude-max*`) whose Hermes reader cannot answer (the coding tool skips its usage fetch while its telemetry is off), cockpit reads the plan's own windows itself (`cockpitlib.claude_oauth`): the coding tool's local login (`$CLAUDE_CONFIG_DIR/.credentials.json`, else `~/.claude/.credentials.json`), read-only, never refreshed, never logged; an expired token is an error and the gate keeps its last good reading. A provider Hermes answers for is read as before. The Usage page's Pace panel and `cockpit pace --json [--days 0,1,2,3,4] [--start HH:MM] [--end HH:MM] [--peak] [--fresh]` show, per window, the ideal % by now (the quota ceiling `plan_window_max_pct` spread over the window's active hours), the verdict (ahead / on / behind, ±3 points), the % projected at the reset, the budget per remaining active hour and the binding window, plus this week's efficiency (tokens per card run, failed or retried runs, Opus share, cache-read share). With `--peak`, weekday 05:00-11:00 America/Los_Angeles is left out of the spendable hours. Insight only: pace never gates a card. A new kind of plan is one `PlanPaceSource` subclass registered in `cockpitlib.pace`.

## Plugins beside cockpit

Another Hermes plugin can start and follow cards through cockpit's own rules. It does not write the board or the records itself.

- **Its pack block.** `plugins.<name>` in `pack.yaml` is that plugin's settings. Cockpit hands the block to the plugin's `cockpit_pack.py` `validate(block, pack_dir)`, which returns the block it will use or raises with the reason. A plugin that is not installed loads unchecked, and `doctor` says so. Two keys in the block are cockpit's, and the validator never sees them: `card_kinds: {kind: {title, flow, role}}` and `kickoff_modes: {mode: {lane_kind, capacity_bucket, title_kind, preflight, text, label}}`.
- **Its lane.** `kickoff.lanes: {mode: seat kind}` picks the seat a mode starts on, for cockpit's modes and a plugin's. An unknown mode is refused. It never falls back to intake.
- **Its calls.** `cockpitlib.api` (`API_VERSION`, signatures pinned in `tests/contract/cockpit-api.json`). A plugin calls `api.require(N)` first with the version it was built for: every version from `API_MIN_SUPPORTED` to `API_VERSION` is served, so a plugin built for an older API keeps working on a newer kernel; a newer one is refused and told to update cockpit. `start_card` runs the Kick off page's checks: halt, twin, capacity, the lane, a slot, the browser loan. `policy="release"` records the go on the plan instead of asking for it, and says so on the card. An `idempotency_key` gives one card however often it is sent. `repos` (default none) are recorded on that one card: its own PRs read them. Each is a `repos.yaml` `name`, a repo's optional `label` (its short name), or the one name it prefixes with a dot (`core` for `core.engines.example.net`); a name that matches none or several is refused with a `CockpitError` naming it (`<x> is not a repo of this pack`, `<x> is ambiguous (…)`) and no card starts. Given repos, the result carries the resolved names as `repos`. Recording them also adds each repo's `repos.yaml` `skills` to the card and limits the card's PR pane to those repos. They never fan the card out: a rework still starts one card, with its `max_runtime_seconds`. `board_cards`, `runs` (with each run's metadata), `comment`, `answer`, `block`, `unblock`, `outbox_create`, and `halt.write` and `halt.clear` act through Hermes's board functions and the outbox.
- **Its cards.** Housekeeping does not settle, return or unstrand a card of a plugin's kind. It touches `<records>/wake/<plugin>` with the card id instead.
- **Its Inbox rows.** A file at `<records>/inbox/<plugin>/<id>.json`, `{id, icon, what, action_label, href, tone}`, is a row on the human's Inbox that links to the plugin's page. `api.inbox_row` writes one. The Inbox also lists every blocked card and every card Hermes moved to triage, with its block reason, and an answer releases either.

## Helpers

`helpers: helpers.yaml` in `pack.yaml` names the dev stack, tunnels and local services the human starts and stops from one place. Each helper is an argv template (`{pack}`, `{workspace}`, `{root}`, `{records}`, `{verb}`, `{choice}`, `{helper}`) with its verbs. `depends_on` starts what it needs first, and `composite` names a helper made of others. `options` lists the choices a `{choice}` takes, or names a command that prints them. `who` is `human` (the default), `lane` or `both`, and `warn` and `self` make the page ask for confirmation first. Each group has a status command whose output is read as `name: state (detail)` lines or as JSON rows. A `skipped` row stays on the page. Every command answers like a slot command: exit 0 ok, 1 failed, 2 still working, 3 a dependency is down. When a dependency fails, the helpers that need it are skipped with exit 3. A run still going is not started twice. Records and logs are under `<records>/helpers/`.

```sh
cockpit helper list
cockpit helper run web start
cockpit helper status --json
```

## Publishing without a click (opt-in)

By default nothing leaves without the gatekeeper's endorsement and the human's publish. A pack may let one scope go without the click:

```yaml
outbox:
  auto:
    - scope: release
      types: [push-branch, open-pr, pr-edit, pr-comment, jira-transition]
```

A card started with `policy="release"` (a plugin's `cockpitlib.api.start_card`) records the scope, and so do the rework, test and review cards that follow it. The housekeeping step `auto-publish` endorses and publishes the intents those cards' lanes write, if their type is listed. Every check a publish makes still runs: verify, the lease and the read-back, the rebase-only proof, the local-reference scan. Some things still wait for the human, with the reason on the intent: an approval or a review's verdict, a push to a base branch, and a body that holds a stored secret. `ticket-done` and `infra-note` are never published. The step never runs inside a lane.

## Licence

hermes-cockpit is source-available under the [PolyForm Noncommercial License 1.0.0](LICENSE): personal and other noncommercial use is free. Commercial use needs a separate written licence from the author; see [COMMERCIAL.md](COMMERCIAL.md).
