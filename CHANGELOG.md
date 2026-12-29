# Changelog

What changed, for someone who runs cockpit. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Before 1.0, a pack key may change; each change is listed here with what to write instead.

## [Unreleased]

### Added

- **Several packs side by side.** One installation may bind several projects, each with its own workspace, board,
  records, seats and their histories, rules, skills, logins and vault. `cockpit pack list`, `add`, `default` and `remove`
  manage them; `~/.hermes/cockpit.yaml` may name several under `packs:` with a `default:`. Two packs may not share a
  workspace, a worktree or volumes folder, a board, a local clone, or a slot's port or folder; `cockpit pack check` names
  each clash. See docs/operations/multiple-packs.md.
- With several packs, a lane that names a file, a folder to work in, a search or a session of another pack, or starts
  Hermes as another pack's seat, is refused, and a card goes only to a seat of its own pack. This keeps packs from mixing by mistake; it is not a security boundary
  between them.
- **Experimental, off by default: a barrier for a pack** (`cockpit pack add --barrier`, `cockpit pack barrier NAME on`).
  Its lanes then run inside bubblewrap, which hides the other packs from them. It needs Linux and a Hermes with host
  sandboxes, such a lane runs no background command and sends no files, and it is not a security boundary.
  `barrier.containers` and `barrier.reach` in `pack.yaml` name what those lanes may reach.
- The packs share the seat and slot totals, monthly budget, plan percentage, shared-browser hours, quota reads and
  provider holds, kept under `~/.hermes/cockpit/installation/`. A pack has seats and slots of its own up
  to its `seats.max`, so a machine total of 4 can be 3 in one pack and 1 in another.
- With several packs, every command takes `--pack NAME` after its words and every dashboard request names its pack. The
  web and Desktop pages label each row with its pack and ask which pack on forms. One selector in the Desktop's toolbar
  names the pack every page shows, or all of them; Platform and Vault show one pack at a time, the default one when all
  are selected. Tickets and QA evidence have the pack in a column of its own. A request
  that needs a pack and names none is refused.
- With several packs, Settings saves the installation's part apart from each pack's own, every message starts with its
  pack, and `cockpit setup`, `cockpit doctor` and the check before an update cover each pack when none is named.
- With several packs, each has its own scheduled jobs (`ci-watch-<pack>` and so on) at its own hours; `cockpit setup`
  writes them and removes the ones registered under the old names.
- Adding a second pack renames the seats that are there to `<lane>_<pack>`, all of them or none; `cockpit migrate seats`
  does the same by itself or takes the suffix off again.
- Cockpit's records say which pack they are of. `cockpit migrate packs` stamps the ones that do not, keeping a copy
  first; run it before a second pack is bound.
- On a forge host two packs use, each needs a sign-in of its own, and `cockpit doctor` names one that has none. A lane
  inherits no variable another pack names as its tracker sign-in.
- `cockpit vault copy` copies one login to another pack's vault.
- **Settings has a box per plugin and pack.** Each plugin that reads a pack is a row, each bound pack a column; a box turns
  the plugin on or off for that pack without a restart. A plugin may bring its own settings (`complete` in its
  `cockpit_pack.py`), so a pack needs no block for it. A box nobody touched follows the pack file, as before. See
  docs/plugins.md.
- A plugin's Inbox row may stand for the drafts it names (`intents`): their rows fold into it, and its pane publishes them
  in turn. A plugin's card kind may borrow the pack's skills (`skills_of`) and a plugin may name its own tickets
  (`ticket_keys`).
- `cockpit gate` records the commit each repo's gates judged. Plugins read it, a ticket's checkout and its drafts with
  `ticket_gate`, `ticket_checkout` and `ticket_drafts`.
- With several packs the toolbar has one button per plugin, and a plugin's page can follow the selected pack.
- **The Desktop page stays on one gateway, whatever chat is open.** The chat of an agent without cockpit no longer turns the
  page into "404: Plugin not found". With a chat on another gateway open, the page says so and offers to open a chat on its
  own, and then the way back to yours. Its gateway is the first where cockpit answered; another can be picked on the page.
- `cockpit init` with a workspace already bound adds the new one as another pack (`--name` names it).
- Plugin API version 2: every function takes `pack`, `packs()` lists the bound ones, and `using(pack)` makes the calls
  inside it act for that pack. Version 1 is still served.
- A rollback is refused while a folder in use is one an older cockpit would not look in.
- A rebind of the same workspace keeps the root, worktree and volumes folders the binding names; `init --rebind` to
  another workspace takes none of the old one's seats, holds or budget along.
- The worktree pass keeps a ticket folder with a checkout deeper down that it has not judged.
- On Hermes 1.1 `setup` and `doctor` no longer fail on the version.
- A review's `threads_file` row may carry `in_reply_to` instead of `path` and `line`: it replies in that comment's
  thread, inside the pending review, and the Inbox shows where each reply goes. A row without a body, or with both
  forms, is now refused when the intent is made.

### Internal

- Lane, ticket key and pack name are value types (`cockpitlib.ids`), and a seat's kind is read from its lane name in one
  place. Nothing written or shown changes.

### Security

- **A tester seat stays on `deny` while another plugin or hook may ask for a person.** A tester's unattended run answers
  yes to Hermes's questions so that it can use the browser, and that included another plugin's. Such a plugin or hook
  command now holds the seat on `deny` until the pack names it in `agent.tester_asks_accepted`; `cockpit doctor` says
  which. A plugin that lists no hooks in its `plugin.yaml` counts too. Run `cockpit setup --rerender` after updating.

### Fixed

- A password the vault generates always has a small letter and a capital. Now and then one had only the one or the other,
  which a site that asks for both refuses.
- `cockpit pack effective` and the key reference name the default of `desktop.live_jobs`, 20; an empty value still means it.
- **A lane's `cockpit ci`, `cockpit flow` and `cockpit outbox rework|chain` know the card it is running.** Hermes takes the card
  out of the environment of a lane's shell, so each was refused with "is not this card's ticket (no card)" on the lane's
  own ticket. The board now says which card the lane runs; with none, with two, or for another ticket it is still refused.
- **A ticket starts in the slot it holds when its pack holds all of its number.** With several packs, a ticket's own idle
  slot counted against the pack's `seats.max` as if it asked for one more, so once every slot of the pack was held no
  held one could be worked in, and each start was refused with "no free dev seat". The number itself is unchanged.
- Live's "all jobs" no longer holds up the other pages. It merges the 20 newest jobs, and any a lane works on, unless
  `desktop.live_jobs` says another number; older jobs stay in the list to pick. The same stream is read once at a time, a
  lane's sessions are read once, and only the rows shown are rendered.
- A pack that names no `hours.standup` gets no daily standup job. It was made for midnight and failed every night; setup
  removes it, and its red row goes.
- With several packs bound, a lane is refused the other packs' clones, worktrees and volumes too, and a lane that takes
  a slot counts the slots the other packs hold.
- With several packs bound, the pages' lists answer again when the host runs a FastAPI that mounts each route under its
  full path; they were refused with "no pack given".
- A pull request with 30 or more reviews, or a pending review with 30 or more comments, is read in full.
- **A breakdown card never names another ticket's slot.** A slot number asked for in a breakdown went onto the cards
  as it was, held or not, so a lane could work against another ticket's stack. A held or unknown number is now `auto`,
  and lanes are told that `cockpit slot status` says which slot is the ticket's.
- **A pending review shows its drafted summary.** It was made with an empty one, so you saw the findings without it on
  the code host, and a later new summary was refused. For a review already pending with no summary, set the summary when
  you submit it.
- **A running session keeps its tools after a plugin update.** It checked the new pack with the other plugin's code as
  it had first imported it, refused every tool that changes anything and left its card blocked. A refused plugin block is
  now checked again with the plugin read from disk, and a refusal says what failed to load.
- **An open intent pane reads one row, not the whole Outbox.** The pane asks for its intent every few seconds, and each
  time every intent's PRs and CI were read. It now reads those of its own ticket only.
- **The Board page reads the board once for every finished ticket's last activity.** It read the whole board again for
  each of them, so the page slowed down with every ticket that was done.
- **The Outbox list reads each pull request's record once.** It read and prepared the same record twice on every
  refresh, once for the ticket's pull requests and once for the intent's own.
- **The Tickets page runs git only on a checkout that changed.** It ran git on every checkout of every ticket on each
  refresh. A commit, a branch switch, a push or a fetch still shows at once; an edited file shows within a minute.
- **The link to another plugin's page stays in the tab row.** On a Desktop that pads plugin pages, the link dropped
  below the tabs. It is now in the row and as tall as the tabs.
- **Diagrams are drawn without a pack setting.** A mermaid block showed as hard-to-read source unless the pack named
  `desktop.mermaid_url`. The Desktop's own renderer now draws it, a code block in a tracker document keeps its language,
  and a pack that names a module keeps using it, with its load errors shown.
- **Apply patch works on a note for the workspace itself.** It refused with `no worktree`, since the workspace has no
  ticket checkout. The patch is now committed on the workspace: only its files, on the branch already checked out, and
  nothing is pushed.
- **Apply patch commits with the pack's git settings.** It tried to sign with the person's own key from the service that
  runs cockpit, and the commit was refused where that key is not available to it. `agent_credentials.git_config` now
  applies to this commit as it does to cockpit's other ones.
- **`cockpit setup` keeps a Hermes config it can read.** With `plugins.enabled` written as a bracketed list it added a line
  under it, and Hermes could no longer read the file. A form it cannot edit is now refused, and the file is left alone.
- **A failed `after_add` is not forgotten.** Running `cockpit worktree add` again handed out the half-prepared checkout as if
  it were ready; it now prepares it again. A program that is missing is one line, and `{pack}` is filled in.
- **`bin/cockpit` runs on the plugin's own `.venv`** when `python3` has no PyYAML, as the quickstart says. With no `.venv` it
  prints the two commands that make one.
- **`cockpit init` reads a project better.** A repo's base is its origin's main or master before the branch you are on, its
  name is the one on the code host, its own `scripts/check` or `make check` is offered as its gate, and the pack has the
  checkpoints the starter's `implement` skill asks. `--here` makes a repository the workspace. After `--no-bind` it prints
  the command that binds the pack.
- `cockpit <command> --help` prints what the command does and its options, and `cockpit gate` inside a ticket's checkout
  runs that repo's gates.
- `cockpit pack check` warns about a script the pack names and does not have, and a base branch the clone does not know. A
  `ticket_pattern` that takes only your own project's keys is accepted.
- A push that the repo's own hook refuses says what the hook printed.
- The descriptions of `sacred` and `infra_paths` say what they match: neither protects a file from the file tools.

### Added

- **The stale-worktree pass can count a merged pull request's commits as pushed.** With
  `worktree_gc.merged_prs_count_as_pushed: true`, a checkout whose commits are on no remote only because its pull
  request was merged by rebase or squash goes like any other stale checkout: the ticket's pull requests of that repo are
  all merged or closed, one is merged, and no commit of the checkout is newer than its last head. A pack without the key
  behaves as before. See `docs/operations/worktrees.md`.
- **A plugin's Inbox row can offer a copy button.** An action with `copy` puts that text on the clipboard, such as a
  command or a prompt for a coding assistant. See `docs/plugins.md`.
- **A test kickoff that brings the ticket's slot up.** The preflight step `tester_slot_up` (`kickoff.preflight.test:
  [tester_slot_up]`) keeps a ticket's own slot, checked as `tester_slot` does; for a ticket that holds none it claims a
  free slot, warms it, and places the card on that slot's tester seat, blocked as `waiting for the slot`. The new
  housekeeping step `release-slot-waiters` starts the card once the slot answers ready, and says a failed bring-up on
  the card once. A card of the ticket still open on a worker or tester seat refuses the kickoff. A test on an
  environment without a slot runs neither step. A pack that does not name the step behaves as before. See
  `docs/customize/kickoff-preflight-and-lanes.md`.
- **A privileged login per environment.** `privileged` may list one lending rule per environment under `logins`
  (`environment`, and optionally `label`, `origin`, `on_deny`), beside the block's `scope` and `on_deny`. A request
  lends the login of its own environment's rule, at that rule's origin; a request for an environment no rule lists, or
  whose login is not stored, is an Inbox row with Deny only that says how to store it. The block lines a lane writes,
  the demo card, the board's pill and the help text name the card's environment (its `Environment:` line), and
  `cockpit vault human-add` takes `--title` so two logins of one person stay apart. A rule's label matches the stored
  login's title or e-mail. The single-login form loads and lends as before, except that a label that matches no stored
  login no longer lends another privileged login in its place. Doctor warns about a rule whose environment the pack
  does not list, and about a rule no stored privileged login fits.
- **Repos without PR checks.** A repo's entry in `repos.yaml` may say `pr_checks: none`, with a required
  `pr_checks_reason`. The CI watch, an approval that waits for green CI, and the submit of an APPROVE then count CI as
  satisfied for that repo. Each shows the reason: on the CI record, on the Outbox row, and in the approval's receipt
  under `ci`. Without the declaration, a commit with no checks waits as before, and what waits now says that the repo
  has reported no checks and how to declare it. Plugins read the declaration with
  `plugin_api.repo_checks(repo, pack=None)`. A pack without the keys behaves as before. See
  `docs/customize/repos-without-pr-checks.md`.
- **Credentials of the agents' own.** A pack may name `agent_credentials`: a command put in front of cockpit's forge
  calls, git settings for its remote and commit commands and for every seat, a `status` and an `unlock` command (one
  Inbox row with Unlock while locked, no automatic publish, a doctor warning), and a key the vault is sealed with
  (`cockpit vault rekey --to-keyring-key`). A pack without the block behaves as before. `cockpit vault rekey` is
  refused to lanes. See `docs/customize/agent-credentials.md`.
- **Git hooks** in `.githooks/`, turned on by `scripts/git-rules install`: the commit subject, the branch name, the
  author's address, staged files and each commit about to be pushed are held to the rules `CONTRIBUTING.md` states,
  with an optional local list of private names and an optional approval step before a push. Nothing changes for a
  checkout that does not install them.
- **Personal values.** In any value of a pack's YAML files `{home}` is the reader's home folder and `{local.<name>}`
  is the value an optional `pack.local.yaml` beside `pack.yaml` gives that name, so one pack is shared unchanged and
  each person keeps their login, branch prefix and folders in a file of their own; a soul takes `{{HOME}}`.
  `cockpit init` writes `pack.local.example.yaml` and a `.gitignore` for the real file. A pack that uses neither token
  and has no such file behaves as before. See `docs/customize/personal-values.md`.
- **`cockpit demo gate`** plays one ticket through the outbox gate in a sandbox under the temp folder, with no Hermes,
  no code-host account and no tracker: a lane's own `git push` is refused, then intent, verify, endorse and the human's
  send. See `docs/demo.md`.
- **A tracker protocol.** `tracker.kind: local` keeps tickets as files; `tracker.browse_url` is a ticket's page as a
  template; a tracker command may answer reads (`tracker.reads: [comments, me, status]`), which turns the comment watch
  on for it. A pack that sets none of these behaves as before.
- **GitHub Issues as the tracker.** `tracker.kind: github-issues` makes the issues of one repo the tickets: `GH-12` is
  issue 12, read and written through the code host the pack already publishes to (with `forge.kind: local`, through
  files). `tracker.status_labels` and `tracker.closed_statuses` carry more statuses than Open and Closed as labels.
  `cockpit init --tracker github-issues` writes it. See `docs/customize/tracker-github-issues.md`.
- **A key registry.** Every key a pack may set is listed as data, with its shape, its default and one sentence on what
  it does. It is held against the validators, both fixture packs and the code that reads each key.
- **`cockpit pack effective`** prints every setting of the bound pack with the value in force and where it came from;
  **`cockpit pack explain <key>`** prints one key with its meaning.
- **`cockpit describe --json`**: the kernel's commands, intent types, kickoff modes and card kinds as data, for a tool
  that would otherwise read the source.
- **`cockpit update apply --to <commit>`** stops an update at a named commit, and **`cockpit update rollback`** moves
  the installation back, never below a release's floor.
- **`cockpit update rehome <url>`** moves an installation to another repository that holds the installed tree, without
  changing a working file; `--dry-run` compares and reports, and `--undo` takes the move back.
- **Release automation**, as files that take effect in a public repository: weekly dependency updates, static
  analysis, the OpenSSF Scorecard, and a release from a signed tag with SBOMs and build provenance.
- **The Chat pane's terminal widget is part of the bundle.** It was fetched from a content network each time the pane
  opened; now the page loads nothing at run time. `THIRD-PARTY-NOTICES.md` names what the bundle carries.
- **Hashed lock files** (`requirements.lock`, `requirements-test.lock`, written by `scripts/lock`): CI, a release and
  the self-update install from them, every file checked against its recorded hash. `jsonschema` and `httpx` moved to
  the `test` extra: no run-time code imports them.
- **Updates can require a signed tag** (opt-in): with signers named in a tracked `UPDATE-SIGNERS` file or in
  `COCKPIT_UPDATE_SIGNERS`, only a tag one of them signed is offered and applied. Without them nothing changes.
- **An update pre-flight.** The incoming commit is run against the live pack before the checkout moves, and an update
  that would change a setting's value without declaring it is refused.
- **`scripts/replay`** proves that a new kernel reads an installation's real records exactly as the running one does.
- **Generated references**, written from the code by `scripts/gen`: pack keys, commands, intents, notify events,
  doctor's lines, the plugin API, and JSON schemas of the pack files for editor completion.
- **Documentation**: a short README, concepts, a quickstart, the security model, operations pages, and one recipe per
  extension point.
- **`cockpit init`** writes a first pack for a workspace: it detects the repos, their base branches and the test
  commands their files suggest, prints the files it would write, and writes nothing without `--write`. It never
  replaces a file, never guesses what production is (`--production-host` or `--no-production`), and binds the
  workspace last, once the pack loads.
- **A starter pack** under `starter/`: seven generic skills, a common soul and one working script for each of five
  command contracts (notify, tracker, verify, helper, slot). `cockpit init` copies it into the new pack.
- **Neutral names.** A pack names its forge and its tracker as `forge.org`, `tracker.url` and `tracker.project`; a
  tracker intent is typed `tracker-comment`, `tracker-create` or `tracker-transition`; the tracker kind for Jira's
  REST API is `jira`; and a diff against the base branch is asked as `base`. Each has that one name.
- **Doctor checks for a first installation**, each a warning: the coding tool's program, the programs a failure video
  needs, the code host's command line (and, with `--online`, its sign-in), a notify key no kernel code sends, an
  unset tracker credential variable, a repo folder that is not there, and a Python without PyYAML.
- **`scripts/check`** runs everything CI runs as one command, cheapest first, and ends with `CHECK pass` or
  `CHECK fail` and the failed steps. CI runs exactly that.
- **A linter, a formatter and a type checker**, as steps of `scripts/check` that CI requires: `ruff` holds the rules
  and the layout (`[tool.ruff]` in `pyproject.toml`), and `mypy` runs as a ratchet: a file may have as many type errors
  as `tests/contract/type-errors.json` counts for it and no more. The whole Python tree was formatted once, with no
  change in meaning.
- **A complexity ratchet.** No function may grow past 15 decisions or 80 lines; the ones already over are listed in
  `tests/contract/complexity.json` and the list only shrinks. `scripts/baselines` writes both baselines.
- **Doctor names three more things**: an entry of `terminal_deny` or `production_hosts` that is no regular expression
  (a security error), a list of `egress.yaml` or a repo's `gates` written as one text (a warning), and a Hermes patch
  release older than the one `plugin.yaml` asks for (an error).
- **The Desktop pages can be used from the keyboard.** A clickable row, tile or card takes Tab and answers Enter and
  Space, and a button that shows only a sign has a name.
- **`cockpit pack pin`** prints the lines a pack adds so that a default which is going to change no longer decides
  anything for it (`--all`: any default). It never writes. The defaults listed for change are in
  `kernel/cockpitlib/pending_defaults.json` (none today), and `cockpit pack effective --sources` marks the values
  that come from one. See `docs/operations/pinning.md`.
- **A pack words its test reports and names its run files**: `testflow.title`, `testflow.banners` (`ok`, `not_ok`,
  `in_progress`), `testflow.evidence_dir`, `testflow.plan_file` and `testflow.results_file`. Each has a
  plain default, and a report is read back by the same words it is written with.
- **A pack words its standup note**: `standup.sections` (a heading per section; an empty one hides it),
  `standup.order` and `standup.chat_file`. A pack without the block gets the kernel's plain headings.
- **The comment ids of an earlier pipeline's watch records are read by the pack's mapping**: `migrate.yaml`
  `records.watch_id_prefixes`; a pack that names none has none. A `migrate.yaml` that cannot be
  read stops the PR watch's pass with a health line instead of announcing old comments as new.
- **The pages' help texts that name a team's skills are the pack's**: `desktop.hints` (`review`, `bumps`, `bumps_tab`,
  `rereview`, `bumps_start`), each defaulting to words that name no skill.
- **The Live page lists a pack's own seats in order.** The job stream sends the seats in force by kind and number, so
  a fourth worker or a second reviewer is listed beside its kind and no longer after everything else.
- **`cockpit pack check --all`** reports every problem of a pack, where a load stops at the first; a check that waits
  for a failed one says which. The plain `pack check` prints what it always did.
- **An origin check for the dashboard routes**, off unless `COCKPIT_ORIGIN_CHECK` is set: the router then answers 403
  to a request whose `Origin` is another site's. No `Origin`, a loopback origin, the address the request was sent to and
  each origin in `COCKPIT_ALLOWED_ORIGINS` pass. See `docs/security.md`.
- **Two doctor lines for a pack's own egress rules**: an error when the pack's denies refuse a plain `git status`,
  `git diff` or `git log` to a worker (`egress.pack-refuses-read`), and a warning that names a key of `egress.yaml` no
  rule reads, with the closest known key (`egress.unknown-key`).
- **A bug report is a pull request** that adds one failing test under `tests/reports/`; there is no issue tracker.
  `CONTRIBUTING.md` and `CLA.md` say how a change is proposed and under what agreement.
- **A contribute skill** and `AGENTS.md` for a coding assistant: every wish is placed on a ladder (a pack recipe, a
  plugin, a pack key, a kernel change) before any code is written, with an evaluation set of ten scenarios.

### Changed

- **A watcher row's Run now lets a long job finish.** Run now killed its job after a minute, so a job that runs longer
  (the weekly export) never wrote its record and its red row could not be cleared from the button. A job that ends within
  20 seconds answers with its output as before; a longer one goes on in the background until it ends, a second Run now
  meanwhile says it is already running, and the answer says the row updates when it ends.
- **Hermes 1.0 is a checked version.** `cockpit doctor` no longer refuses Hermes 1.0 as another major version. The recorded
  config, tool and board shapes were re-read from Hermes 1.0.2 and its hook probe passes; what changed (new tools, three
  new tool inputs, a few config keys) is in the commit. Behaviour of the board functions was not run again.

- **The release's Python SBOM is written by `scripts/sbom`**, from `requirements.lock` alone, instead of a third-party
  action that installed its generator at release time without pinning it. The document is CycloneDX 1.5 JSON, like
  the desktop's, and the same lock writes the same file. `scripts/check` gains a `workflows` step that reads the
  workflows and the updater's configuration for leaked tokens, poisonable caches and unsafe triggers (`zizmor`,
  offline; required in CI). See `docs/proposals/workflow-scanner-and-own-sbom.md`.
- **The tracker intent types are `tracker-comment`, `tracker-create` and `tracker-transition`**, in the command line,
  an intent's id and file name, and every pack key that names an intent type. `skills.yaml` refuses a key under
  `intent` that is no intent type.
- **The licence is AGPL-3.0-or-later.** The project is open source under the GNU Affero General Public License,
  version 3 or any later version, in place of the noncommercial licence it carried before publication; a commercial
  licence is available on request (`COMMERCIAL.md`). `LICENSE` is the licence's own text, `NOTICE` names the copyright
  holder, every source file states both in its first lines, and `REUSE.toml` covers the files that cannot.
- **The token guard reads every tracked file for text shaped like one team's data**: a ticket key, a pull-request
  number, a board card id, a home path, a date in a code comment, a word of a product. Vendor names are matched in any
  letter case. Each exception is one listed line with its reason (`tests/token-allow.txt`). CI takes the private names
  from the secret `EXTRA_TOKENS`; a push to the default branch fails without it.
- **A tracker note in the Inbox says "Tracker comment"** unless the pack's tracker is Jira. The `/repos` route sends
  `tracker_kind`.
- **Doctor probes a newer Hermes instead of refusing it.** A newer minor is accepted, with a note, when its hooks
  answer the recorded shapes in a live probe.
- **The starter pack is under 0BSD.** The files `cockpit init` copies into a new pack ask nothing of the copy, so a
  pack made from them is yours. Everything else stays under AGPL-3.0-or-later.
- **The coverage gate counts branches too**, and its figure is written once, as `fail_under` in `pyproject.toml`.
- **Doctor sorts what it finds into errors, warnings and notes.** Only an error fails doctor and setup; `--strict`
  makes a warning fail too, `--json` prints every finding as data, and each error and warning comes with the line
  that resolves it. A line that failed doctor before and is now a warning: a missing or empty `staging.yaml`, no repo
  gate, a helper's missing program, a full seat memory file, provider drift, a stale Desktop copy, a cron the pack
  turned off or rescheduled, a provider dependency that could not be asked, a plugin block that is not checked, an
  unsealed key with nothing stored.
- **A plugin built for an older API version keeps working** on a newer kernel.
- A default applied where a pack key is read must be on a reviewed list, so a new one cannot appear unseen.
- **A record is written whole or not at all.** Every record write goes through one path (`store`): the bytes go to a
  temp file beside the record and replace it in one step, so a reader sees the old file or the new one and never half
  of either. A write outside it must be on a reviewed list that only shrinks. The bytes of every record are unchanged.
- **An intent is written under its ticket's lock** (`outbox/<ticket>/.lock`), and a writer whose copy changed
  underneath is refused instead of overwriting the newer record; an intent being published is not written by anyone
  else until it has left. The card index, the tickets and the pull requests kept in files take a lock the same way. A
  lock or a temp file is never listed, committed or read as a record.
- Hermes's databases are opened through one read-only helper.
- The test suite passes on any machine: no test reads the installation, a time zone or a git author. The large
  regression file is split by area.

### Removed

A pack that still writes a removed key does not load (`unknown key <name>`); an update that would change what a pack
means is refused or announced by its pre-flight (`docs/operations/update.md`).

- **Pack keys with one name each.** `github_org`, `jira_url` and `jira_project` are gone: write `forge.org`,
  `tracker.url` and `tracker.project`. `standup_hour` is gone: write `hours.standup`. `tracker.kind: rest` is gone:
  write `jira`.
- **Defaults that were one team's habits are neutral.** A pack that wants the earlier value writes it:
  `finding_labels` is empty (was `[B, CS, Q, PP, NTH]`; with no tags only a suggestion block asks for work);
  `testflow.title` is `Test run` (was `Test Run`), `testflow.banners.ok` and `.not_ok` are `Passed` and `Failed`
  (were `Tested and Ok`, `Tested and Not Ok`), `testflow.evidence_dir` is `evidence` (was `evidences`),
  `testflow.plan_file` is `test-plan.md` (was `test-scenarios.md`), `testflow.review_mark` is `ready for review`
  (was `ready for your review`); `standup.chat_file` is `standup.chat` (was `standup.slack`) and the headings
  `standup.sections.testings`, `developments`, `opened`, `reviews`, `created` and `waiting` are `Tested:`,
  `Developed:`, `Opened:`, `Reviewed:`, `Created:` and `Waiting on others:` (were `Testings:`, `Developments:`,
  `Opened PRs:`, `PR reviews:`, `Tickets created:`, `Waiting on colleagues:`); `desktop.diff_held_suffix` is empty
  (was `-wt`); the `desktop.hints` texts and `forge.rereview_job` name no skill of a pack; and
  `records.watch_id_prefixes` in `migrate.yaml` is empty (was `rc`, `ic`, `rv` for `inline:`, `issue:`, `review:`).
- **Names with one spelling.** The verbs `watch-rc` and `state-commit` (use `watch-base` and `workspace-watch`), the
  kickoff modes `worker`, `tester` and `reviewer` (use `rework`, `test` and `review`), the diff mode `rc` and the
  field `commits_rc` (use `base` and `commits_base`), and the watcher names `weekly-export` and `perf` (use `export`
  and `perf-sync`). `cockpit describe --json` no longer lists `verb_aliases` and `kickoff_mode_aliases`.
- **Readers of earlier installations.** A `test_run_<n>` folder is shown only when the pack's `testflow.run_dir`
  names it; setup no longer removes the cron jobs and scripts `rc-watch` and `state-commit`; and the doctor check
  `pack.spelling-conflict` is gone with the second spelling it compared.


### Updating an installation from before this release

- **Convert the records first.** An intent stored as `jira-comment`, `jira-create` or `jira-transition` is not listed
  until it is renamed to its `tracker-*` name, in the file, its name and every record that quotes its id.
- **The update ends with a traceback, once.** The kernel that applies the update was started before the modules were
  renamed, and its last step looks up a module by the earlier name (`No module named 'cockpitlib.afterupdate'`). The
  checkout, the dependencies and the gateway restart are done by then. Run `cockpit setup --rerender` and
  `cockpit doctor` yourself, and restart the Desktop.

### Fixed

- **A tester's unattended run can use the browser again.** Newer versions of Hermes ask for approval before every
  `browser_exec`, and the seats' `approvals.single_query_mode: deny` refused it, so no browser test ran. Tester seats
  now carry `approve`; every other seat stays on `deny`. What else `approve` would allow a tester stays refused by
  cockpit, judged by Hermes's own rules: flagged terminal commands, writes to a remote repository, `execute_code` and
  desktop actions. A multi-file patch is now held to a tester's write roots too. Run `cockpit setup --rerender` once
  after the update; until then doctor reports seat drift for the testers. One case is not covered: see
  `docs/security.md`.
- **An intent that names a PR in a repo the pack does not have is refused when it is written.** A `pr-comment`,
  `pr-edit`, `pr-review-submit` or `pr-patch-apply` for a repo that is neither one of the pack's nor already recorded
  for that ticket (a short label instead of the repo's name, a typo) was accepted, failed at every publish with "not
  found", and kept the pull request watch red for ever. The refusal lists the pack's repos and names the one the given
  name starts, when there is one. A pack that lists no repos takes any name, as before.

- **A dropped intent no longer keeps its PR in the pull request watch.** The watch followed every PR any intent named,
  and the outbox keeps a dropped intent for ever, so dropping an intent for an unreachable PR did not turn the watch
  green. A PR that a dropped intent alone names is no longer read.

- **The Desktop's pages answer in time when it opens on a large board.** The Inbox, the Outbox and the Board each read
  the whole board, rendered every PR comment again and parsed the CI checks file once per record, and the Desktop
  asks them together: on a board of a few thousand cards none answered within its 30 seconds, so the Inbox stayed
  empty. The board is now read again only when it changed, a rendered comment and the checks file are kept until
  they change, and the Inbox reads the summary of an answer only when it shows that answer.

- **The Outbox and Inbox list answers in time on a large board.** The list read the whole board again for every row
  whose commit had CI cards, so on a board of a few thousand cards it took longer than the Desktop waits; the Desktop
  asked again and the abandoned reads kept the gateway busy. The board is now read once per list.

- **`cockpit doctor` no longer calls a seat drifted for a setting Hermes keeps itself.** Any top-level key of a seat's
  `config.yaml` that starts with an underscore (`_config_version`, `_default_plugins_installed`) is Hermes's own
  bookkeeping: it is neither compared nor wiped by `cockpit setup --rerender`. A seat that differs in a setting cockpit
  renders is still reported.

- **A plugin's Inbox row shows only the buttons that work.** An action with no way to act was drawn as a button that
  did nothing, and an action with no label shifted the ones after it, so a press sent another button's request. The
  kinds of button are now listed in `docs/plugins.md`.

- **An update that adds a key to every item of a list can declare it once.** The pre-flight matched a declared key only exactly or as a prefix, so a key added to each repo needed one line per index of one pack's list. A declaration may now name a list item with `[]` (`repos.yaml:repos[].pr_checks` covers every repo); this release declares the two repo keys it adds that way.

- **A rebase-only push of a stacked branch whose parent has landed.** The rebase drops the parent's commit, as
  `git rebase` does, and the proof counted that as a changed patch, so the push was refused. A commit on the remote
  now counts as dropped when the base gained its exact patch since the old merge-base and the branch no longer
  carries it. The receipt says how many commits were dropped. Any other difference is still refused, including a
  parent squashed from several commits or edited before it landed; the refusal says to push that rebase as a normal
  push.
- **A tracker transition finds its way through the workflow.** A move with no direct transition took one step and
  stopped (`no transition means 'In Test' from 'To Do', nor from [...] after one step there`). On a tracker that says
  what a status leads to only once the ticket is in it (Jira), the move now walks breadth first to the shortest way of
  at most 4 moves, never through a done or uncategorised status unless it is the target, never back past the start,
  and names the way in the receipt (`from To Do through In Progress, In Review: ...`). With no way, the ticket is
  walked back to the start and the error names every status tried and the ones not taken.
- **The standup note knows a pack's own bump batch.** A batch ticket was recognised only by the prefix `BUMPS-`, so a
  pack on any other `forge.bump_batch` template, the kernel's default `{project}-BUMPS` included, had its batch listed
  as ordinary work. The note now asks the same matcher the outbox does, and still reads the old prefix.
- **The diff pane finds the remote branch of a repo with its own held-branch suffix.** Only `-wt` came off a branch
  name; now the repo's `branch_suffix_when_held` does. A repo that names none loses the pack's
  `desktop.diff_held_suffix`, which is empty unless the pack names one.

- **`cockpit publish --all` no longer stops at a move that already left.** A move the tracker reaches only through
  an earlier move sends that earlier one first; the batch now reads each intent again before its turn, so the earlier
  one is not sent twice and is not refused as changed.
- A tracker or forge key written with no value (`tracker: {url: }`) is read as an absent key; it stood as the text
  `None`.
- A pull-request link on any forge is written to a card as `repo#n`, not only a `github.com` one.
- **A review label with a space or a slash is taken off.** The label went into the code host's address as it was, and
  the removal was refused; a label, a branch and an id are now encoded there.
- **The pause after the code host refuses a burst twice is kept by every process.** It was never written (an import
  that named no module, caught in silence), so each process went on asking.
- **A ticket whose page cannot be built is named without a link** in the standup note and the review messages; a pack
  with no tracker address got a link to `/browse/<key>`.
- A pattern Python warns about (`[` inside a set) loads without printing that warning.
- The CI watch never reads a lock or a temp file in a ticket's `ci/` folder as a commit's record.
- Two tests that failed now and then on unchanged code fail only what they mean to (the CI watch's forgotten commit,
  the gate scan without `/proc`).
- A running card whose worker is gone is handed back, so it and the cards behind it move again.
- A pull request is not offered for publishing while the push of its own branch is still to go out.
- A pull request whose base branch left the remote goes back for its rebase by itself.
- A ticket's pull requests name each other whichever way the second one went out.
- A ticket's second pull request under review gets its own card.
- A lent login is not taken back by the housekeeping pass that runs beside its approval.
- A standup note sent the afternoon its window opened no longer swallows the next morning's.
- An infrastructure note that was applied is no longer an Inbox row.
- Pairing a staged intent in an amend is refused with the reason, instead of answered "amended".
- A lane's own command finds its card on the board when its shell was not told which card it runs.
- A ticket's cards sit on the stack the ticket holds, and a stack reserved in error has a way out.

### Security

- **What was endorsed is what is published.** An endorsement records the digest of each drafted file, and a publish
  refuses a draft that changed since.
- **Only the gatekeeper or the human endorses.** Any other lane is refused, and the endorsement names who gave it.
- **Applying an update is the human's act**, on the route, in the command and in the kernel's own denies.
- **A ticket key names one folder.** A path, a dot name or an empty key is refused by the routes and by the kernel.
- **Text from outside is quoted as data** on cards and in prompts, and cockpit reads no option out of a quote.
- The kernel's push deny reads git's own arguments, so an option between `git` and the verb does not carry a push past
  it.
- **A pack's `allowed.reads` is held to the kernel's denies.** An entry that was a push, a code-host write or a commit
  without hooks ran because the list was read first; the kernel's denies are judged first now, and doctor fails on
  such an entry (`egress.allowed-read-denied`, a security check). An allowed read is past the pack's own rules, as before.
- **A changed remote and a push setting are refused behind git's own options too**: `git -C dir remote set-url`, a
  write to `remote.*.url`, `remote.*.pushurl`, `url.*.insteadOf`, `core.sshCommand`, `core.hooksPath` or `alias.*`,
  `git config --edit`, an alias given as `git -c alias.…`, and `git send-pack`.
- **An endorsement binds the attachments too**, and a pending review is submitted with the summary it was posted with:
  an attachment or a drafted summary that changed after the approval is refused.
- **Every path from a ticket key is built in one checked place** (`paths.qa_of`, `outbox_of`, `worktree_of`), and a test
  reads the source to keep it so. A ticket folder that is a link out of the records is refused.
- A halt marker is written and removed for a named ticket only: `halt.write("")` made a marker at the records' own
  level and is refused now, as every other write with no ticket key already was. One left there is still read.
- A pack file that is not YAML, or a value whose shape no check expected, is refused as a pack error that names the
  file or the check; it raised a raw error before.
- A command holding a NUL byte is checked by the fence like any other; it raised an error out of the check before.
- A changed file named like an option reaches a pack's verify command as a path.
- A link's target in rendered markdown is never scanned again, so it cannot grow a second link or an attribute.
- The Desktop hands an address from a record to the system only when it is a web address.
- **Doctor's security checks are a pinned list.** Each is an error, no flag or pack key downgrades one, and a change to
  the list waits for the owner.
