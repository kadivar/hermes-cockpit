# Find a ticket's PRs

## Goal

The PR watch follows the PRs the pipeline opened, and with `forge.discover_prs` the ones you opened by hand on a
branch it pushed. A PR someone else opened for the ticket was never found: the only way in was a record written by
hand under `qa/<ticket>/pr/`. With this key, a ticket's page has a **Find PRs** button. It lists the open PRs of the
forge's organisation whose title or head branch names the ticket key, each marked `watched` (it has a record) or
`new`. You tick the new ones and confirm; the watch follows them from its next pass.

## The pack lines

In `pack.yaml`:

```yaml
forge:
  org: example
  find_ticket_prs: true
```

`find_ticket_prs` is `true` or `false`. A pack without it, or with `false`, behaves as before: no button, no forge
search, and the add is refused.

## The script contract

There is no script. `kernel/cockpitlib/ticket_prs.py` does the work, and the routes are in
`dashboard/cockpit/routes/ticket_prs.py`:

- **Finding** (`GET /ticket-prs?ticket=<key>&look=true`) only reads. It asks the forge's search (`search_prs` in
  `kernel/cockpitlib/forges/base.py`) for the key and keeps the PRs that name it as itself: `TASK-10` is not found in
  `TASK-101`. An unreachable forge, or one without search, gives an empty list. Without `look` the route only says
  whether the key is on, which is how the page decides to show the button.
- **Adding** (`POST /ticket-prs-add`, `{ticket, prs: [{repo, number, url}]}`) writes, for each PR that has no record,
  `{ticket, repo, number, url, state: "open"}` at `qa/<ticket>/pr/<repo>-<number>.json`, under the record's lock. A
  record that is there is never rewritten, and nothing is deleted. A ticket or a repo that is a path is refused, and
  then nothing is written. No role is set: the watch's next read decides author or reviewer, as for every PR.

It is a local act of yours, like Forget on a PR: no intent, nothing published, the forge only read.

On GitHub the search reads a title's words, and a head branch only by its start (`head:<key>`): a PR whose key is only
in the middle of its branch name is found by the local forge but not there.

## A copy-paste example

The lines above, then open a ticket on the Tickets page and press **Find PRs**.

## How to test it

`cockpit pack explain forge.find_ticket_prs` prints the value in force. With `forge.kind: local`, open a PR in the local
forge whose title carries the ticket key, press **Find PRs**, tick it and confirm: `qa/<ticket>/pr/<repo>-<number>.json`
appears, and the next `cockpit watch-pr` reads it.
