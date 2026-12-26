# Several packs

One installation may bind several independent projects and work on them side by side: each with its own workspace, pack,
board, records, seats, logins and accounts. Bind a second pack when the projects are yours to run from one machine and you
want one set of pages, one budget and one gateway for them. Two machines, or two Hermes homes, need none of this.

**The packs are kept from mixing, not walled off from each other.** Each pack's lanes work from its own files, skills,
instructions, histories and logins. Every lane still runs as your user, so one that goes looking, or is steered by text it
reads, can reach another pack. For a pack that must not be read by another, use a separate operating-system user or a
virtual machine.

With one pack bound nothing described here applies: no seat changes its name and no command needs `--pack`.

## What it needs

- Two packs that do not clash: distinct workspaces, `wt` and `volumes` folders, board names, local clones, and slot ports
  and folders. `cockpit pack check` reads every bound pack and names each clash.
- Containers named after the pack: cockpit checks ports and folders, and a slot script's Compose project names are the
  pack's to keep apart.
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
- The pages list every pack's rows with the pack's name; the selector in the toolbar narrows all of them to one. A form
  opens on the selected pack, or else the default (`cockpit pack default NAME --write`).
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

### Seats of each pack

Settings holds the machine's total of each kind of seat. A card running or a slot held in one pack counts against it
for all: one pack's cards can hold the only slot. Give each pack a number of its own (Settings with that pack
selected, or `seats.max` in its file) and it has the seats and slot numbers up to that number and no more. For three
slots in one pack and one in another at the same time, give the packs 3 and 1 first and then raise the total to 4,
since a saved number creates its seats at once; each pack then needs slot commands for its own number only. A pack
with no number may use all of the total, and has seats for all of it. A kind set to 0 starts nothing in that pack.

## What keeps them apart

- Each pack has its own seats, so sessions, memory, skills and rules are not shared.
- A card goes only to a seat of its own pack, and a lane works its own pack's board.
- A lane that names a file, a folder to work in, a place to search or a session of another pack is refused, and so is one
  that starts Hermes as another pack's seat. This reads
  what a call says: a path built at run time, or one inside a script, is not seen.
- Records say which pack they are of, and each pack has its own jobs, vault and accounts.

## The barrier (experimental, off by default)

A pack's lanes can also be run inside an operating-system sandbox that hides the other packs from them:

```sh
cockpit pack add shop --workspace ~/work/shop --barrier --write   # when binding it
cockpit pack barrier shop on --write                              # or later
cockpit pack barrier shop off --write
```

It needs Linux, a working [bubblewrap](https://github.com/containers/bubblewrap) (`bwrap`) and a Hermes that offers plugins
host sandboxes; without them it cannot be turned on. It limits what **that pack's** lanes reach. It does not hide that
pack from the lanes of a pack without one. It is not finished: read
[what it does not cover](../security.md#the-barrier) before you rely on it.

Its lanes also give up some things. They run no background command (keep what must run, a development server for one, in
a slot command), a card sends no files, and only listed tools answer. They reach Docker containers by their labels
(`barrier.containers` in `pack.yaml`; by default `cockpit.pack=<name>`) to list, read, start, stop and exec in them;
`docker run`, `build` and `compose up` belong in a slot command. The Hermes home and the other packs' folders are empty to
them; name a folder of their own outside their checkouts in `barrier.reach` and run `cockpit setup`.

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
