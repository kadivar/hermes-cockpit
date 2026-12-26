# Several packs

One installation may bind several independent projects and work on them side by side: each with its own workspace, pack,
board, records, seats, logins and accounts. Bind a second pack when the projects are yours to run from one machine and you
want one set of pages, one budget and one gateway for them. Two machines, or two Hermes homes, need none of this.

With one pack bound nothing described here applies: no seat changes its name, no command needs `--pack` and no barrier is
set up.

## What it needs

- Linux, with [bubblewrap](https://github.com/containers/bubblewrap) (`bwrap`) working and a Hermes that offers plugins
  host sandboxes. Without them a second pack is refused; macOS is refused.
- Two packs that do not clash: distinct workspaces, `wt` and `volumes` folders, board names, local clones, and slot ports
  and folders. `cockpit pack check` reads every bound pack and names each clash.
- On a forge host both packs use, a sign-in of each pack's own (`agent_credentials.forge_command` and `git_config`).
  `cockpit doctor` warns while one of them signs in as whoever the machine is.

## Adding a pack

Do this with no card open and no chat or lane working on a seat.

```sh
cockpit setup                      # writes every seat's pack name
hermes gateway stop
cockpit migrate packs              # counts the records that name no pack
cockpit migrate packs --write      # stamps them and writes the binding under packs:, keeping a copy
cockpit init ~/work/second --no-production          # prints what it would write
cockpit init ~/work/second --no-production --write  # writes the pack and binds it
cockpit setup
cockpit doctor
```

`init` with a workspace already bound adds the new one beside it, under the folder's name or `--name`. A pack you already
have is bound with `cockpit pack add NAME --workspace DIR [--pack FILE] --write`. `init --rebind` keeps its meaning: the
new workspace takes the old one's place.

Both packs have a `worker-1`, so the seats that were there are renamed to `<lane>_<pack>` in Hermes and on new cards.
Cockpit's own pages and commands keep the lane's name. The files the seats had are kept under
`~/.hermes/backups/profiles/`, the records under `~/.hermes/cockpit/stamp-backups/`, and each binding that was replaced
beside `cockpit.yaml`.

## Working with several

- A command about one pack takes `--pack <name>`; without it, it is refused with the bound names. `cockpit setup`,
  `cockpit doctor` and `cockpit pack check` without it cover every pack.
- A lane acts for its own pack and needs no flag.
- The pages list every pack's rows with the pack's name, and can be narrowed to one. A form opens on the default pack
  (`cockpit pack default NAME --write`).
- A pack that does not load is named in its own row and by `cockpit doctor`; its lanes stop, the others keep working. An
  update is refused while any bound pack would not load under the new code.

## What is shared

| Item | Scope |
| --- | --- |
| records, intents, cards, halts, receipts, the board | each pack's own |
| workspaces, worktrees, volumes, scratch, slot ports and state | each pack's own |
| seats and their profiles, rules, skills, egress rules | each pack's own |
| forge account, git author, tracker token, vault | each pack's own |
| secret masking | every pack's secrets, everywhere |
| model provider, quota, pace, seat and slot totals, monthly budget | the installation's |
| the gateway, the Hermes browser, the desktop | the installation's; what is lent is kept per pack and ticket |
| scheduled jobs | a pack's jobs once a pack, the machine's once |

A card running or a slot held in one pack counts against the totals of all: one pack's cards can hold the only slot.

## What keeps them apart

Every lane runs inside a barrier that hides the other packs' folders, sign-ins and containers. Read
[what it does not cover](../security.md#several-packs-the-barrier-between-them) before you rely on it: the machine's
network is shared.

The containers a pack's lanes may reach are named by their Docker labels (`barrier.containers` in `pack.yaml`; by default
`cockpit.pack=<name>`). Lanes may list, read, start, stop and exec in them; `docker run`, `build` and `compose up` belong
in a slot command.

## Going back to one pack

```sh
cockpit pack default <the pack that stays> --write
cockpit pack remove <the other> --write     # its workspace and records stay on disk
hermes gateway stop
cockpit migrate seats --back --write        # the seats lose the suffix
cockpit setup
```

`pack remove` is refused for the default pack and for one with open intents or running lanes. The removed pack's seats
stay as profiles and `cockpit doctor` names them; delete them with `hermes profile delete` when nothing in them is needed.

To go back to a cockpit that knows one pack only, do the above first, then `cockpit update rollback`: it writes the
binding in the form that cockpit reads.
