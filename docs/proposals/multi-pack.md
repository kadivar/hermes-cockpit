# Several independent packs in one installation

Status: proposed. Merging it accepts the decisions below; the code follows in later changes, and a change that departs
from one says so in its pull request.

## The wish

Several independent projects run side by side from one installation, each fully defined by its own pack: its repositories,
board, seats, rules and credentials. Nothing of one project reaches another unless this document says it is shared.

Who else wants it: anyone who works on more than one project on one machine. Today the installation binds one workspace
([setup-and-doctor.md](../operations/setup-and-doctor.md)), so a second project means a second user account or a binding
edited by hand between them.

## The principle: no silent pack

Code that creates or changes something is given the pack. It never falls back to "the" pack.

- Kernel paths and records take the pack as an argument. A missing one is an error: `no pack given`.
- A default pack exists for one purpose only: what a form preselects and a list filters by, where the person sees it.
- With two or more packs bound, a command needs `--pack`, and a link without `?pack=` asks.
- A lane's environment carries `COCKPIT_PACK_NAME`. A lane without it is refused.
- A new plugin API function requires the pack. An older one takes `pack=None` only while exactly one pack is bound.

## Binding

The binding stays in the file `cockpitlib.paths.binding_file()` names, `~/.hermes/cockpit.yaml`. Every reader already
goes through that function and `load_binding()`, so moving the file later is a change to one place and is not needed here.

```yaml
default: alpha
packs:
  alpha: {workspace: /path/a-workspace, pack: /path/a-workspace/cockpit-pack/pack.yaml}
  beta:  {workspace: /path/b-workspace, wt: /path/wt-b}
```

The one-pack form (`workspace:`, `pack:`) stays valid and reads as one pack. A pack's name is a slug
(`cockpitlib.ids.PackName`) and unique in the file. Two packs may not share a workspace, a worktree folder, a volumes
folder or a board; loading the binding checks this and names the pair.

## Where the pack comes from

At each entry point the pack is set explicitly, once: the CLI's `--pack`, a dashboard route's parameter, a lane's
`COCKPIT_PACK_NAME`, a scheduled job's argument. It is passed on as an argument where a record is created or changed, and
kept in a context variable only for reads deep in a call chain. A worker thread is started with a copy of the context.

## Lanes

`COCKPIT_LANE` stays the bare lane (`worker-1`). The Hermes profile and the card's assignee are `<lane>@<pack>`
(`worker-1@beta`) once two or more packs are bound. `cockpitlib.ids.Lane` is the one reader of a lane name; it learns the
`@<pack>` suffix, so a role is never taken from a name anywhere else. With one pack bound, names do not change.

## What is shared

| Item | Scope | Why |
| --- | --- | --- |
| records, intents, cards, halt markers, receipts | per pack | they are the project's history |
| worktrees and volumes | per pack, distinct folders enforced | one project's code never sits in another's tree |
| board | per pack, unique slug | cards are claimed by board |
| lanes, seats, Hermes profiles | per pack | a seat's rules and skills are the pack's |
| egress allowlist, denied tools, path fence | per pack | the fence is the pack's |
| forge account, git author, tracker token | per pack | an act is signed as that project |
| vault and its backups | per pack, strict | a secret belongs to one project |
| secret scrubbing | the union of all packs | a secret leaking across is still scrubbed |
| platform map, staging environments | per pack | they describe one project |
| notifications | per pack, prefixed with its name | the person sees which project speaks |
| model provider, quota, pace, slots, seat capacity, monthly budget | shared | one resource underneath, like the machine |
| browser, Hermes gateway, desktop appearance | shared; what is lent is keyed by pack and ticket | one of each exists |
| usage | shared figures, consumption attributed per pack and filterable | one bill, several causes |
| scheduled jobs | a pack's jobs per pack, the machine's once; one budget | jobs act on a project or on the machine |

## The screens

Every list shows the pack as a chip and filters by it. Every create form has a pack selector. Settings has an
installation part and a per-pack part, with the default pack in the first. With one pack bound, nothing new is shown.

## Migration

One command, run once, a dry run first:

1. The binding becomes `packs: {<name>: ...}` with `default` set. The name is the pack's own.
2. Every existing record is stamped with its `pack`. The write is preceded by a backup and followed by a count per record
   type, equal to the dry run's.
3. Vault items without a pack get that pack, explicitly.
4. Installation settings are seeded from the pack.

After it, the kernel refuses a record without a stamp. Going back is restoring the backup and the old binding file.

## What this needs first, and what it does not

Needed: the value types in `cockpitlib.ids`, and these small changes, each made with the step that needs it:

- A module cache whose key holds no path gains the pack in its key; a single-slot cache becomes keyed. No shared cache
  layer is required.
- `load()` keeps returning the pack as a mapping. It already carries its own folder and name; no typed pack object is
  required.
- New per-pack code goes into new modules where one would otherwise grow past the complexity limit. No package split is
  required first.

## Ways not taken

- A pack recipe: there is one binding per installation.
- A plugin: paths, records and the fence are the kernel's.
- A pack key: the matter concerns several packs, not one.
- One Hermes home per project: it duplicates the gateway, the quota and the budget, which are one resource.

## Decisions to confirm

1. No silent default pack, and every existing record stamped once.
2. The binding stays in `~/.hermes/cockpit.yaml`.
3. `<lane>@<pack>` for profiles and assignees, only with two or more packs.
4. The scopes in the table above.
5. No cache layer, typed pack object or package split is a precondition.
