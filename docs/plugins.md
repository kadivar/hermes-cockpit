# Plugins beside cockpit

Another Hermes plugin can start and follow cards through cockpit's own rules. It does not write the board or the records
itself. The functions it may call, with their pinned signatures, are in
[reference/plugin-api.md](reference/plugin-api.md); the recipe for adding a card kind or a kickoff mode is
[customize/plugin-card-kinds.md](customize/plugin-card-kinds.md).

## Its pack block

`plugins.<name>` in `pack.yaml` is that plugin's settings. Cockpit hands the block to the plugin's `cockpit_pack.py`
`validate(block, pack_dir)`, which returns the block it will use or raises with the reason. A plugin that is not installed
loads unchecked, and `doctor` says so.

Four keys in the block are cockpit's, and the validator never sees them:

- `card_kinds: {kind: {title, flow, role, skills_of}}`. `skills_of` names a list of the pack's `skills.yaml` `kickoff`
  (`worker`, `review`, `analyst`) that a card of this kind carries when the pack lists none for it.
- `kickoff_modes: {mode: {lane_kind, capacity_bucket, title_kind, preflight, text, label}}`
- `page: {label, path}`, a link to the plugin's own page.
- `ticket_keys`, a pattern from `^` to `$`: the keys of tickets the plugin makes itself, taken beside the pack's
  `ticket_pattern`.

## Its box in Settings

Settings lists every plugin that has a `cockpit_pack.py`, with a box per bound pack. A box nobody touched is on when the
pack gives the plugin a block. Ticked, the plugin runs for the pack; without a block it needs a second function in its
`cockpit_pack.py`:

```python
def complete(block: dict, pack: dict, pack_dir: str) -> dict:
    """The whole block, cockpit's four keys included. `block` is what the pack wrote, {} when only the box is ticked.
    Raise with the reason when the plugin cannot run for this pack: the box is then grey and says so."""
```

It is asked about a block the pack wrote too, so a pack may write two lines and leave the rest to the plugin. `pack` is the
loaded pack, with its `repos` and `skills`. Cleared, the plugin's page link, kickoff modes, settings and Inbox rows are
gone for that pack and `api.plugin_block` answers `{}`; its card kinds and ticket keys stay known, so a card that runs
ends as usual. A change counts from the next load of the pack, without a restart.

## Its lane

`kickoff.lanes: {mode: seat kind}` picks the seat a mode starts on, for cockpit's modes and a plugin's. An unknown mode is
refused. It never falls back to intake.

## Its calls

`cockpitlib.plugin_api` (`API_VERSION`, signatures pinned in `tests/contract/cockpit-api.json`). A plugin calls `api.require(N)`
first with the version it was built for: every version from `API_MIN_SUPPORTED` to `API_VERSION` is served, so a plugin
built for an older API keeps working on a newer kernel; a newer one is refused and told to update cockpit.

`start_card` runs the Kick off page's checks: halt, twin, capacity, the lane, a slot, the browser loan.

- `policy="release"` records the go on the plan instead of asking for it, and says so on the card.
- An `idempotency_key` gives one card however often it is sent.
- `repos` (default none) are recorded on that one card: its own PRs read them. Each is a `repos.yaml` `name`, a repo's
  optional `label` (its short name), or the one name it prefixes with a dot (`core` for `core.shop.example.test`). A
  name that matches none or several is refused with a `CockpitError` naming it (`<x> is not a repo of this pack`,
  `<x> is ambiguous (…)`) and no card starts. Given repos, the result carries the resolved names as `repos`. Recording
  them also adds each repo's `repos.yaml` `skills` to the card and limits the card's PR pane to those repos. They never
  fan the card out: a rework still starts one card, with its `max_runtime_seconds`.

`board_cards`, `runs` (with each run's metadata), `comment`, `answer`, `block`, `unblock`, `outbox_create`, and
`halt.write` and `halt.clear` act through Hermes's board functions and the outbox.

`ticket_checkout` (where a ticket's code is, its commit, its base), `ticket_gate` (the last run of the repo's gates and
the commit it judged) and `ticket_drafts` (what waits in the outbox) only read.

## Its cards

Housekeeping does not settle, return or unstrand a card of a plugin's kind. It touches `<records>/wake/<plugin>` with the
card id instead.

## Its Inbox rows

A file at `<records>/inbox/<plugin>/<id>.json`, `{id, icon, what, action_label, href, tone}`, is a row on the human's
Inbox that links to the plugin's page. `api.inbox_row` writes one.

A row may also carry `detail`, and then the Inbox opens a pane for it:
`{title, status: {text, color}, brief, fields, actions, footer}`. `brief` is markdown, and each of `fields` is
`{label, text}` or `{label, items}`. A row that names its `ticket` also gets Chat and Open IDE.

Each of `actions` is `{label, hint, danger}` and one of these fields, which says what its button does:

| Field | A press |
|---|---|
| `act` | hands it back to the plugin, as `act` in `<records>/acts/<plugin>/<id>-<place>.json`, `<place>` being the action's index in the list. The plugin deletes the file when it takes it |
| `href` | opens that page of the app |
| `copy` | copies that text to the clipboard, such as a command or a prompt for a coding assistant |

An action with no `label`, or with none of these fields, gets no button. Having taken a press, the plugin may write on
the row `detail.said` (what came of it, markdown) and `detail.pressed` (the places it took, so their buttons are not
offered again).

A row may name outbox items in `intents: [id, ...]`. While a publish is all they wait for, their own rows fold into it, and
its pane lists them in that order with one button that publishes the ready ones in turn.

## Its page and the selected pack

With several packs, the Desktop's `<html>` element says what cockpit's selector shows: `data-cockpit-pack` (empty for all
packs) and `data-cockpit-default-pack`. The window gets a `cockpit:pack` event on each change. Cockpit shows one button per
plugin, whatever the number of packs, and the plugin's page follows these.

## Linking a plugin into the seats

`extra_plugins` in `pack.yaml` names plugins cockpit links beside itself: each `{name, path, where}`, where `where` is
`root`, `seats` or a list of seat kinds.

## Trust

A plugin runs in Hermes's process with the human's environment. It is trusted code, like the pack
([security.md](security.md#trust-boundaries)).
