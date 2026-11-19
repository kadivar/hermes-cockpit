# Updating cockpit

Hermes's own `plugins update` runs its security scan on every update, and a kernel built on subprocess reads as "caution"
there with no way to accept it short of turning scanning off for every plugin. Cockpit therefore updates itself, from the
Settings page or the shell. Applying an update is a human act: a lane's call is refused.

```sh
cockpit update            # what is installed, and what the last check saw
cockpit update check      # git fetch origin; how many commits the checkout is behind (housekeeping does this hourly)
cockpit update apply      # fast-forward; the kernel's dependencies when pyproject changed; no stale bytecode;
                          # the Desktop bundle time when the UI changed; Hermes's install record; a gateway restart;
                          # then, on stderr, the one line left to you
cockpit update apply --to <commit>      # the same, stopping at that commit instead of the repository's head
cockpit update rollback                 # back to the commit the last update came from; then what follows an update
cockpit update rollback --to <commit>   # back to that commit, when it is behind the installed one
```

`apply` and `rollback` also take `--no-restart`, which leaves the gateway as it is.

The Settings page shows the installed commit, the repository's state and two buttons, Check now and Update now; the Inbox
carries a row while the repository is ahead. A checkout with local edits is refused. After an update the gateway restarts
by itself (it drains running jobs first).

What is left to you comes as one line for this machine's shell, from `cockpit update apply` (its last lines) and from the
Settings page and the Inbox row after Update now, with a copy button: the plugin's launcher by its real path
(`~/.hermes/bin/cockpit` where setup linked it, the checkout's `bin/cockpit` otherwise, `py -3 "…\bin\cockpit"` on
Windows), then `setup --rerender` (the
seats on the new kernel), `doctor`, and the Desktop started again when its UI changed (on macOS a command; elsewhere the
line ends on a reminder). The steps are joined with `&&`, so the line stops at the first failure.

## `--to`

`--to` takes a hash, a tag or any name git resolves. The commit must lie on the repository's line between the installed
commit and its head: one that origin does not have, or one behind the checkout, is refused with the reason. It passes the
same pre-flight, and afterwards the page and the Inbox row count what is still ahead.

## The pre-flight

A pack that fails to load stops every lane, so an update is checked against the live pack before the checkout moves.

1. `apply` exports the incoming commit to a temporary folder (always removed).
2. It runs that commit's own `bin/cockpit pack check` there against the bound pack, and refuses the update with the
   check's last line when it fails. The checkout stays where it was.
3. When both the incoming commit and the installed kernel have `cockpit pack effective --json`, the two answers are
   compared and any value that differs refuses the update, unless the incoming tree lists the key under
   `effective_changes` in `UPDATE-CHANGES.json` (a key covers what is under it). Declared changes are printed.

No flag skips it. An installation with no workspace bound has no live pack: it updates and says the pre-flight was
skipped. The check runs on the plugin's present environment, so a commit that needs a new dependency to load the pack is
refused until that dependency is installed; the refusal says so when `pyproject.toml` changes with it.

## What bypasses the pre-flight

`hermes plugins update` and a manual `git pull` (or any other git command) in the plugin folder move the checkout without
the pre-flight, without the dependency refresh and without the one line left to you. Use `cockpit update apply`.

## Rolling back

An update records the commit it came from, and `cockpit update rollback` moves the checkout back to it (`git checkout -B`
of the same branch, so the branch still follows origin); `--to` names another commit, which must be behind the installed
one on the checkout's own history. A checkout with local edits is refused.

A release that older code cannot follow (a record format, say) carries a tracked file `UPDATE-FLOOR` at its root whose
first line is a commit: from then on a rollback goes no further back than that commit, and a floor file that names no
commit refuses every rollback.

The older code meets the live pack first: its own `pack check` must pass, as before an update (the comparison of
effective values is left out, since going back changes them on purpose). Then the same steps follow as after an update:
dependencies, bytecode, the Desktop bundle, Hermes's record, the gateway restart, the one line left to you.

A rollback forgets where the last update came from, so a second one names its commit. Afterwards the record keeps what
was left: the page and the Inbox row still count those commits as ahead, and say they follow a rollback, until the
checkout is brought forward again.

## Proving a new kernel reads your records

[replay.md](replay.md) describes `scripts/replay`, which proves that a new kernel reads an installation's real records
exactly as the one running now does.
