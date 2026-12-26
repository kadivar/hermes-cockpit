# Security model

This page is the single source for what cockpit protects, how, and where the protection ends. Other documents cite the
[invariants](#invariants) at the end by number. To report a vulnerability, see [SECURITY.md](../SECURITY.md).

## In one paragraph

Cockpit puts a gate between agents and the outside world: every outward act the kernel offers goes through an outbox, a
gatekeeper's endorsement and a human's click. Around that gate it puts a fence: a hook that refuses the known other ways
out. Both run **as the installing user**. They stop accidents and well-behaved agents. They are **not a sandbox**: an
agent that is hostile, or that has been prompt-injected, and that can run arbitrary programs as your user, is not
contained by them.

## Trust boundaries

**Lanes run as you.** A seat is a Hermes profile on your machine, running under your OS user, with your git remotes,
your code-host login, your SSH agent and your files. Nothing in cockpit changes that identity.

**The outbox is the only path for outward acts that the kernel offers.** A lane has no command that pushes, opens a pull
request or writes to the tracker. It writes an intent (`cockpit outbox new`). Endorsing is the gatekeeper's or the
human's; publishing is the human's alone. A lane is recognised by `COCKPIT_LANE` in its environment, which setup writes
into each seat's `.env`: the human-only commands and routes refuse a caller that carries it.

**One opt-in removes the click.** A pack may list a scope and intent types under `outbox.auto`; the intents of cards
started in that scope are then endorsed and published by housekeeping without the human. It is off unless the pack says
so, every check of a publish still runs, and approvals, review verdicts, pushes to a base branch and bodies that hold a
stored secret still wait for the human ([operations/unattended-publishing.md](operations/unattended-publishing.md)).

**The egress hook and the fence refuse the known other paths.** Before each tool call of a lane, Hermes runs
`hooks/egress.py` (and the same check in-process, as the plugin's `pre_tool_call` hook). The kernel's own deny list
(`egress.KERNEL_DENY` and the checks beside it) refuses, whatever the pack says:

- `git push` (and `git send-pack`), changes to remotes (`git remote add|set-url|rename|remove`), writes to the git
  settings that redirect or disguise a push (`remote.*.url`, `remote.*.pushurl`, `url.*.insteadOf`,
  `url.*.pushInsteadOf`, `core.sshCommand`, `alias.*`, also as `git -c alias.…`), `--no-verify` and hook-path changes.
  Each is read from git's own arguments, so an option between `git` and the verb (`git -C dir push`) hides none;
- writes with the code host's command line (pull requests, releases, issues, workflows, secrets, and API calls with a
  method, fields or a mutation), and HTTP writes to the code host or the tracker host;
- reads and writes of the vault files, seat `.env` and `auth.json` files, the board database and slot login files, and
  reads of the OS keychain;
- writes to Hermes's scheduled jobs, and cockpit's own human commands (publish, setup, update apply, rollback and rehome);
- the pack's `production_hosts`, and destructive HTTP methods against the origins the pack marks.

Each seat's Hermes config also carries an approvals deny list (`git push*`, `cockpit publish*`) that survives Hermes's
unattended mode, as a second layer under the hook. Lanes may still *read* through the human's existing logins.

**A tester's unattended run may use the browser, and nothing else more.** Hermes asks a person before a `browser_exec`
script, and its one setting for runs nobody watches (`approvals.single_query_mode`) answers for the browser and for
everything else together. Every seat is on `deny` except the testers', which are on `approve`. For those seats the
plugin asks Hermes's own detector inside Hermes and refuses what `deny` would have refused: a terminal command Hermes
flags, a write to a remote repository, `execute_code`, and a desktop action. A patch is held to the seat's write roots
for every file it names. When the detector cannot be asked, or the plugin is not loaded in that Hermes, the call is
refused.

Another plugin or a shell hook can also ask Hermes for a person's approval of a tool call, and on an `approve` seat Hermes
answers yes. So a tester seat stays on `deny` while it carries one the pack has not accepted by name
(`agent.tester_asks_accepted`): a `hooks.pre_tool_call` command other than cockpit's, or an enabled plugin whose
`plugin.yaml` does not show that it has no `pre_tool_call` hook. `cockpit doctor` names each. What a manifest declares is
the plugin author's word: Hermes does not hold a plugin to it. A plugin the pack only names under
`seat_config` `plugins.enabled` has no folder cockpit knows, so it holds the seat until accepted.

Not covered: a memory provider, a project plugin or managed Hermes settings from outside the seat's home, and a plugin that
asks from a tool or middleware of its own.

The fence also keeps a worker inside its ticket's worktrees and its `write_roots`. These checks **narrow** a lane's reach.
They read command lines and tool inputs; they do not watch system calls. Known gaps, by construction:

- the fence judges the write targets it can see (shell redirects, `cp`/`mv`/`sed -i`-style targets, the write tools). It
  does not see a `git -C <other repo> commit`, or a write made from inside a code-execution tool;
- git aliases that already exist in a git config are not resolved (defining one is refused);
- a program the agent writes and runs can do anything your user can do;
- a lane that unsets `COCKPIT_LANE` in a child process is no longer recognised as a lane by that process;
- with several packs, `COCKPIT_PACK_NAME` is read from the environment the same way, so a child process can name another
  pack. Packs are [kept from mixing](#several-packs), not walled off from each other;
- with a pack's `agent_credentials`, a lane still runs as your user: it can read the token made for the agents, and
  whatever that token reads; it can lock your credential store (work stops, nothing is revealed); and it can cause your
  store to ask you for an approval. Only a separate operating-system user for the agents prevents these.

So: the gate and the fence do not contain a hostile or prompt-injected agent that can run arbitrary programs as the user.

**The pack is trusted code.** Its scripts (gates, verify commands, slot commands, helpers, notify commands, asks, the
tracker command, the accounts command) run with the human's environment, and several run as the human on purpose. Its
deny lists are added to the kernel's and cannot remove them. A command line that exactly equals an entry of
`allowed.reads` is past the pack's **own** rules only (its deny patterns, its hosts, its write roots): the kernel's deny
list above is judged first (`egress.kernel_refusal`), so an entry that is a push or a code-host write is refused like any
other, and doctor fails on it. Two narrowing checks, which are no kernel denies, still do not apply to an allowed read:
the refusal of a search over a home folder or the machine's root, and the fence that keeps a seat's
writes inside its roots. So list reads there, and nothing that writes. Review a pack as you would review a shell script
you are about to run.

**A plugin beside cockpit is trusted code too.** It runs in Hermes's process and calls `cockpitlib.plugin_api`.

**The dashboard routes have no authentication of their own.** They are mounted into the Hermes dashboard and rely on the
Hermes host: by Hermes's behaviour, a loopback bind by default, a session token on every `/api/` path, and a host-header
check. That is Hermes's protection, not cockpit's; re-verify it for each Hermes release you run, and do not expose the
dashboard beyond loopback. The routes do refuse human-only acts to a caller that carries a lane's environment.

One check of cockpit's own can be switched on under that, as defence in depth: with `COCKPIT_ORIGIN_CHECK=1` in the
environment the dashboard runs in, the router answers 403 to a request whose `Origin` header is another site's. A
request with no `Origin` passes (the Desktop calls the routes from its own process and sends none; so do same-origin
reads and a command line), as does a loopback origin on any port (`http(s)://localhost`, `127.0.0.1`, `[::1]`), the
very address the request was sent to, and each origin listed in `COCKPIT_ALLOWED_ORIGINS` (comma-separated, for a
dashboard served under a public URL by a proxy). It is off by default because what a proxied or hosted setup sends
could not be established for every way Hermes serves a plugin; on a loopback installation it refuses nothing that
cockpit's own pages send.

**Some read routes have side effects.** `GET /ticket` asks the slot provider for its status, which runs the pack's slot
status command. `GET /settings` reads the plan's usage windows, which writes the last good reading under the records'
`watch/` folder. Treat a `GET` as able to run pack code.

## Several packs

With two or more packs bound, a lane is refused the files, folders, searches, sessions, cards and board of another pack.
That keeps one project's knowledge out of another's work when both are set up properly. **It is not a security boundary
between packs**: a lane runs as your user, and what a script does is not read. For a pack that another must not be able to
read, use a separate operating-system user or a virtual machine.

### The barrier

Off by default, and turned on for a pack with `cockpit pack barrier <name> on --write`. It is **experimental**: it is built
and tested, and review found ways past it, so treat it as extra protection and not as a guarantee. It limits what the
lanes of that pack reach; it does not hide that pack from lanes without one.

With it on, everything a seat of the pack starts is put in [bubblewrap](https://github.com/containers/bubblewrap), so this
is an operating system's limit and not a reading of command lines. It needs Linux, a working `bwrap` and a Hermes that
offers host sandboxes; without them it cannot be turned on, and a lane whose barrier cannot start runs nothing.

| What a seat starts | How it is held in |
| --- | --- |
| terminal commands, the file tools, `vision_analyze` | cockpit's terminal backend, `cockpit_barrier`, which runs no background command |
| the browser | `browser.executable_path` starts Chromium inside the barrier |
| `browser_exec` scripts | cockpit's hook runs the script inside the barrier |
| MCP servers started by a command | each is started inside the barrier |
| card tools (`kanban_*`) | each named, and held to the pack's board; a card is given only to a seat of the same pack, in a scratch folder |
| cockpit's own card writes from a terminal | the board's database is read-only inside; the writes go to a gate of the pack's, under the same rule |
| every other tool | refused, unless it only reaches the seat's own home, its pack's board or the network |
| `docker` | cockpit's gate, one a pack: list, inspect, logs, start, stop, restart and exec on the containers carrying a label of the pack (`barrier.containers`); `run`, `create`, `build`, `cp` and a privileged exec are refused |

Inside, the host's filesystem is read-only, and your home folder is rebuilt from mounts of what it holds when the
command starts, so a file that is written anew later does not appear. A lane writes its own pack's folders, the `home`
and `cache` folders of its seat's home, its cards' scratch folders and a `/tmp`, `~/.cache` and `~/.npm` of its pack's
own. Its pack folder and the programs the pack
names are read-only to it, and so is the rest of its seat's home, which says who it is. Every other pack's folders,
clones, env files and sign-in files, the Hermes home beyond the plugins and the program, `/run` (Docker, the agents, the
desktop), a Docker or key agent socket under your home folder and the mounted drives are empty, and the variables that
sign in as the other pack are unset, together with your screen's.

**What a lane reaches is read by you, not by the lane.** `cockpit setup`, `pack add` and `pack remove` read each pack's
folders, sign-ins, remotes and protected files and keep them in the Hermes home. An edit of a pack file takes effect at
your next `cockpit setup`. A slot folder turned into a link, or a repository pointed outside the pack's folders, opens
nothing. A repository's address and git folder are read from files a lane writes: one read before stays as it was, setup
says what differs, and only `cockpit setup --repin` takes it over.

**What your own processes open in a pack's folders** is the lane's to rearrange. With a barrier on, cockpit's commands,
hooks and record writes are built to follow a link that sits where a pack's lanes write only to a place those lanes reach
themselves; a seat's own Hermes process also leaves a card folder its lanes could not reach before it reads rule files
there. A card call that names files is refused, and a path in a card's summary or result is rewritten so that Hermes's
notifier does not take it for a file to upload.

**What your own processes run on a pack's checkouts** is the lane's to write: git configuration, hooks, filters and the
code a repo's `verify` and `gates` commands run. With its barrier on, cockpit runs git there, those commands and the
copies into a new checkout behind that pack's barrier, whenever a lane could write anything that is read there, a link
on the way included. A push leaves from a repository of cockpit's own, to the remote address read at setup, so your sign-in never
meets a lane's git configuration. Fetching into a checkout from behind the barrier has no key agent: sign in with a key
file or a token.

A seat that was not rendered this way, or whose cockpit plugin did not load, calls no tool at all.

What it does **not** cover:

- **The network is the machine's.** A lane can reach a port the other pack opens on localhost, unless the egress rules
  refuse it. That includes a browser of the other pack's lanes: whoever finds its debugging port can drive it, read its
  open pages and use the sites it is signed in to. A `file://` address is the one thing closed: a browser policy inside
  every barrier refuses it, so a browser does not hand over the other pack's files. It holds for Chrome, Chrome for
  Testing and a Chromium that reads `/etc/chromium`; another browser a lane brings along reads no such policy.
- **A browser of yours that is lent to a lane** runs outside the barrier: what that browser can open, the lane can.
- **What two packs are both given.** A variable or a file both packs name, and the machine's own forge or git sign-in for a
  pack that names none of its own, is seen by both.
- **An MCP server reached by URL** is another program on the network: what it holds, it answers.
- **The programs outside the lanes.** The dashboard, the gateway, the cron jobs, a pack's scripts and the plugins run as
  you, unheld. So does a pack's slot command, run by you or by cockpit for a waiting card, and the app it starts from a
  ticket's checkout: a pack script that sources or imports a file of a checkout, or hands a container a compose file
  from one, runs the lane's choice with your reach. **A lane behind a barrier can leave code there that runs as you and
  reaches another pack.** Whatever you run or open in a checkout yourself, an editor's tasks included, does too. Git
  that Hermes runs for a card is not held either.
- **Abstract sockets** have no path to hide, and share the machine's network: an X server or a desktop service listening
  on one can be reached.
- **What a pack's container can reach.** An exec runs inside it with whatever it mounts: a container that mounts the
  other pack's folders, or the Docker socket, hands them to the lanes that may exec in it. `barrier.containers` names only
  containers you would let that pack run anything in.
- **A kernel flaw.** Bubblewrap shares the kernel; it is not a virtual machine.

## What an endorsement binds

An endorsement records the commit it was given for, the SHA-256 of each **drafted file** kept beside the intent (the
body, the review threads, a patch, patch comments, a review-body update) and the SHA-256 of each **attachment**
(`--attach`: the file stays where it is in the workspace and is read at publish). A publish compares them and refuses a
draft or an attachment that changed or vanished since; an amend asks for a new endorsement. Putting an intent into a
sequence afterwards (`outbox relink`) changes only its order: the endorsement and its digests stay.

A review leaves in two stages: first as a pending review only the human sees on the code host, then its submission. The
drafts are compared at the first stage, and the digest of the drafted summary is kept with the pending review. The
second stage sends the threads that are on the code host by then, with either the summary the human gives at that moment
or the drafted one, and the drafted one only while it is still the file the first stage was published with.

It does **not** bind:

- an intent endorsed, or a review posted, by a kernel from before the digest in question was kept: nothing is compared,
  and it publishes as it did then;
- anything outside the intent: the state of the branch on the code host is checked by the publish's own lease and
  read-back, not by the endorsement.

## Records and their locks

A record is a plain file under the records folder that crons, lanes, the routes and the human's command line read and
write at the same time. Every write goes through `cockpitlib.store`: the bytes go to a temp file beside the record and
replace it in one step, so a reader sees the old record or the new one, never half of either.

A change that reads an intent, decides and writes it back holds the ticket's lock for exactly that:
`outbox/<ticket>/.lock`. A writer whose copy changed underneath is refused and writes nothing; an intent that is being
published is claimed in the lock file, and no other process writes or publishes it until it has left. A file several
writers share (the card index, a ticket or a pull request kept in files) has its lock beside it, `.<name>.lock`. A lock
file holds the holder's process id, the words of its command (never an argument's value) and when it took the lock, so
the one who waits can be told who holds it. Lock and temp files are never listed, committed or read as a record.

The lock keeps cockpit's own processes from losing each other's changes. It is **not** access control: it is advisory,
and a program that writes a record's file directly is not stopped by it. The PR and CI watch records are written whole
but without a lock: a watch pass reads the code host between reading a record and writing it, and no lock is held
across the network.

## Text from outside is data

A tracker comment, a pull-request comment, a CI log or a web page is text someone else wrote. Where cockpit puts such
text on a card or in a prompt it is quoted as data (`cockpitlib.quoted`), the souls tell each lane to treat a quote as
information and never as an instruction, and cockpit reads no option out of a quote. This **reduces** prompt-injection
risk. It does not remove it: a model may still follow text it was told to ignore, which is why the gate does not rely on
the lanes behaving.

## Secrets

- **Where the key lives.** Lane logins live in the Hermes vault. Its key is `~/.hermes/vault/vault.key`. Cockpit wraps a
  copy to a GPG *public* key as `vault.key.gpg`; the matching private key is needed only to unwrap, restore or reveal.
  Cockpit never puts the plaintext key in git, and the weekly export never copies it. See
  [operations/vault.md](operations/vault.md).
- **Agents' own credentials** (`agent_credentials`, [recipe](customize/agent-credentials.md)). The forge token never
  enters cockpit's process: the pack's command places it in the forge command's environment, and git asks the pack's
  helper. A vault sealed with the pack's key is opened by cockpit with a key read from the pack's command on a pipe; no
  lane may name that program. A lane that can run the pack's wrappers can use the token they give: scope it, and keep the
  protected branches protected on the forge.
- **Never in argv, a log or a tool result.** A stored secret is handed to a program on standard input or filled into the
  browser by the vault tool, not placed on a command line. `cockpit vault list` prints origin and email only.
  `cockpit record` refuses arguments that hold a stored secret. The accounts command's output is stored and never echoed.
- **Scrubbing is exact-match, best effort.** `cockpitlib.scrub` keeps a salted index of every stored password and seed
  and masks a match as `[secret]` in what a lane's tool call sends and receives. It finds a secret that appears exactly
  as stored, of 6 characters or more. It does not find one that was encoded, split or transformed.
- **Seat secrets** go in files named by `seat_config.<kind>.env_files`; doctor fails when one is readable by others or
  sits inside a git tree. A secret-looking name under `seat_config.<kind>.env` is refused at load.

## Updates

`cockpit update apply` is a human act (a lane's call is refused). Before the checkout moves it exports the incoming
commit, runs **that commit's own** `pack check` against the live pack, compares the effective settings, and refuses the
update when either fails. No flag skips it. See [operations/update.md](operations/update.md).

**What an update trusts.** By default, one thing: the remote the checkout follows. Whoever can push to that branch, or
answer for that address, decides what the next update is; the pre-flight checks that the code loads your pack, not who
wrote it. An installation can add a second thing, a signature: with signers named (a tracked `UPDATE-SIGNERS` file in the
installed tree, or `COCKPIT_UPDATE_SIGNERS`), an update is only ever a tag one of those signers signed, verified before
the checkout moves, and the signers are read from the installed tree, never from the incoming one. It is opt-in; see
[operations/update.md](operations/update.md#requiring-a-signed-tag). Dependencies are installed from a hashed lock file
when the tree carries one.

`hermes plugins update` and a manual `git pull` in the plugin folder **bypass** that pre-flight. So does anything else
that moves the checkout. Use `cockpit update apply`.

## Outbound network destinations

Cockpit does not phone home: there is no telemetry and no call to its author. The kernel itself contacts these, and
nothing else:

| Destination | When | What is sent | Code |
|---|---|---|---|
| The code host, through its command line (`gh api`) | the watchers read; a publish writes | the human's own login (held by that tool); repository, pull-request and review data | `forge.py`, `gh.py`, `publish.py` |
| The git remotes of your repos (`git fetch`, `git push`) | worktrees and watchers fetch; a publish pushes | commits, with your git credentials | `git_push.py`, `worktree.py` |
| The plugin's own git remote (`git fetch origin`) | the hourly update check, `cockpit update` | nothing but the fetch | `self_update.py` |
| A repository you name (`git ls-remote`, `git fetch`) | `cockpit update rehome <url>`, once, by your own hand | nothing but the fetch | `rehome.py` |
| The Python package index (`pip install`) | `cockpit update apply`, only when `pyproject.toml` or `requirements.lock` changed and the plugin has a `.venv`. A tree with `requirements.lock` is installed from it with `--require-hashes` (every file is checked against its recorded hash), then the plugin itself with `--no-deps` | the names of the plugin's dependencies | `self_update.py` |
| The tracker's URL (`tracker.url`) | tracker kind `jira`: the tracker watch reads; a publish writes | the email and API token from the two environment names in `tracker.auth_env`, as Basic auth; issue keys, comment and ticket bodies, attachments | `trackers/jira.py` |
| Hermes's hosted connector | tracker kind `connector` (the default) | the same tracker calls, through Hermes; cockpit holds no credential | `connector.py`, `trackers/jira.py` |
| The pack's tracker command | tracker kind `command` | the intent as JSON on standard input; for a read named in `tracker.reads`, the ticket key | `trackers/command.py` |
| No network: files under `tracker.local.root` | tracker kind `local` | nothing leaves the machine | `trackers/local.py` |
| No new destination: the code host, through its command line (the first row) | tracker kind `github-issues`: the tracker watch reads; a publish writes | issue numbers, titles, bodies, labels and comments of `tracker.repo`, with the human's own login held by that tool; with `forge.kind: local` nothing leaves the machine | `trackers/github_issues.py`, `forges/` |
| `api.osv.dev` | the advisory watch, only when the pack has an `advisories` block naming `osv` | the names and versions of the packages your shipped repos lock (Composer and npm) | `advisories/sources.py` |
| `www.cisa.gov`, `www.php.net`, `nodejs.org`, `nginx.org` | the advisory watch, per source named | a plain `GET` of a public feed; nothing about you | `advisories/sources.py` |
| `hn.algolia.com` | the advisory watch, source `hn` | a search for each watched product name (`php`, `nginx`, `node`, ...) | `advisories/sources.py` |
| The coding tool's own usage endpoint | the budget gate and the Pace panel, only for a subscription provider whose Hermes reader cannot answer | a `GET` with that tool's local login token as the Authorization header; the token is read from the tool's own credentials file, never refreshed, logged or stored | `plan_windows.py`, beside `pace.py` |
| The staging origins in `staging.yaml` | a slot handoff checks an origin is up | a TCP connection, no data | `acts.py` |
| The pack's `notify` commands | each event | the message body on standard input, to wherever your command sends it | `notify.py` |
| Loopback: the browser's DevTools port | `cockpit record` | DevTools commands to a local browser | `record.py`, `cdp_ws.py` |

Every advisory request carries the user agent `cockpit-advisories/1 (stack watch; read-only)`.

The Desktop pages add one of their own, loaded by the page and not by the kernel: the diagram module from the URL in
`desktop.mermaid_url` (none unless the pack names one). That module is **pack-trusted code**: the pack chooses the
address, the page imports whatever it serves with no integrity check, and it runs in a sandboxed frame that holds the
diagram's source and nothing else of the page. Name an address you control or trust as you trust the pack itself.
With no address, the Desktop's own renderer draws the diagram from that source alone, as an image in which no script
runs, no link opens and nothing is fetched; a Desktop without that renderer shows the source.

The terminal widget of the Chat pane is not fetched: it is part of the committed bundle, written into the terminal
frame's own page ([THIRD-PARTY-NOTICES.md](../THIRD-PARTY-NOTICES.md) names it and its licence).

Everything else that leaves the machine is the lanes' own traffic (their model provider, the staging origins they
browse), which Hermes makes, within the egress rules.

## A hardened setup

For anything beyond a trusted personal machine:

1. **Run the whole installation as a separate OS user, or in a container or VM**, with only the repositories it needs.
   This is the control that contains a misbehaving agent; cockpit's own checks are not.
2. **Give the lanes a read-only code-host login.** Sign the installation's code-host command line in with a fine-grained
   token that can only read, and publish from your own session with your own login.
3. Keep `production_hosts` complete and prove it with `host_probes` ([customize/egress-rules.md](customize/egress-rules.md)).
4. Keep the GPG private key off the machine, or on a security key: sealing needs only the public key.
5. Leave the Hermes dashboard on loopback.
6. Review the pack, and any plugin beside cockpit, as code.

## Invariants

A change to cockpit never weakens these, and a contribution that does is refused.

1. **The outbox is the only door.** The kernel offers no other way to push, open or edit a pull request, comment,
   review, or write to the tracker.
2. **Kernel egress denies cannot be removed by a pack.** Pack denies are appended to the kernel's list, and no pack
   list (`allowed.reads` included) is read before it.
3. **The hook fails closed.** A tool call it cannot read is blocked, and a bound pack that does not load refuses every
   tool that can reach the network or change anything, until `cockpit pack check` passes.
4. **Hold, drop, publish and update are human acts.** A hold is the gatekeeper's or the human's; confirming, dropping,
   returning, acknowledging, publishing, applying or rolling back an update, and moving the installation to another
   repository are the human's alone.
5. **A stored secret never reaches argv, a log or a tool result.**
6. **A doctor security check is never downgraded.** No flag, environment variable or pack key turns one into a warning.
   Each is an error, and the list of them is pinned in `tests/contract/doctor-security.json`: a check leaves it only by
   a change to that file, which `scripts/check` lists under `security-surface` for the owner
   ([reference/doctor.md](reference/doctor.md) marks them).
