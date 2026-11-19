# Quickstart

Day 0, from nothing to a first ticket. Budget about 30 minutes, most of it answering questions about your own project.

> **Forward reference.** Steps 3 and 5 describe `cockpit init` and doctor's warning tier, which are being added. Until
> they are in your copy, write the pack by hand or from an earlier pipeline ([operations/migrating.md](operations/migrating.md)),
> and read every doctor line as a failure.

Before you start you need what the [README](../README.md#requirements) lists: Hermes, Python 3.11+, git, the code host's
command line signed in as you, a tracker, GPG with a public key, and ffmpeg.

## 1. Install the plugin (2 minutes)

```sh
hermes plugins install https://github.com/kadivar/hermes-cockpit
export PATH="$HOME/.hermes/bin:$PATH"
```

Expected: Hermes reports the plugin installed. `cockpit` is not on your `PATH` yet (setup creates the link in step 4);
until then the program is `~/.hermes/plugins/cockpit/bin/cockpit`.

If `python3` on this machine has no PyYAML, give the plugin its own interpreter:

```sh
cd ~/.hermes/plugins/cockpit && python3 -m venv .venv && .venv/bin/pip install -e .
```

## 2. Enable it in Hermes (1 minute)

Add `cockpit` to `plugins.enabled` in the Hermes config, or in the Desktop: Capabilities → Plugins → Rescan → switch
Cockpit on.

Expected: the Desktop shows the Cockpit pages. The web dashboard is a separate surface: refresh `hermes dashboard` and
open the **Cockpit** tab.

## 3. Write the pack (10 minutes)

From your workspace folder (the one that holds, or sits beside, your repositories):

```sh
~/.hermes/plugins/cockpit/bin/cockpit init
```

It detects your repos, base branch and code-host organisation, asks at most five things (production hosts, the tracker,
the test commands it suggests, the coding tool, the staging origin), writes the pack and binds the workspace in
`~/.hermes/cockpit.yaml`. It overwrites nothing.

Expected: it names the files it wrote, and this passes:

```sh
~/.hermes/plugins/cockpit/bin/cockpit pack check
# pack ok <your pack's name>
```

A refusal names the key and the shape it takes. `cockpit pack explain <key>` prints one key's meaning and the value in
force; [reference/pack-keys.md](reference/pack-keys.md) lists them all.

## 4. Create the seats (5 minutes)

```sh
~/.hermes/plugins/cockpit/bin/cockpit setup
```

It creates every seat as a Hermes profile, the board, the scheduled jobs and the gateway, records the egress hook on each
home's allowlist, and links the program as `~/.hermes/bin/cockpit`. It is safe to run again, and you run it again after a
seat change.

Expected: a line about the vault (`vault init pending` when this machine has no GPG public key to seal with), then
`setup ok`. Setup ends with doctor's checks: a problem is printed and setup exits 1.

## 5. Read doctor (5 minutes)

```sh
cockpit doctor
```

Expected: `doctor: OK`. Otherwise one line per problem; [reference/doctor.md](reference/doctor.md) says what resolves
each. The ones a new pack usually meets:

| Line | Do this |
|---|---|
| `egress production_hosts is empty` | List your production host patterns in `egress.yaml`. |
| `staging origins empty` | Name the origins the lanes may open in `staging.yaml`. |
| `no repo gates` | Give a repo its test commands under `gates` in `repos.yaml`. |
| `vault key not sealed` | `cockpit vault init --key <fingerprint>` ([operations/vault.md](operations/vault.md)). |

## 6. Start a ticket (5 minutes)

Open the Desktop's **Kick off** page, enter a ticket key, and start intake. Intake reads the ticket, writes a plan and
waits for your `go`. After that the worker, the tester and the reviewer take their cards in turn, and what each wants to
send appears in the **Inbox** once the gatekeeper has endorsed it.

Expected: nothing reaches the code host or the tracker until you click Publish on an Inbox row. `cockpit board --watch`
and `cockpit live <ticket>` show the same from a terminal.

## Next

- [concepts.md](concepts.md) for the vocabulary.
- [security.md](security.md) for what the gate and the fence do and do not stop.
- [customize/](customize/README.md) to plug in your own test commands, dev stack, notifications and tracker.
