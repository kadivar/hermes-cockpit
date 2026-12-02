# Repos without PR checks

## Goal

A repo that runs no CI on its pull requests never leaves work waiting for checks that will not come. You declare it
once, with the reason, and every place that waits for green CI counts CI as satisfied for that repo and shows the
reason. Nothing is skipped silently: the reason is on the CI record, on the Outbox row and in the receipt of an
approval that went out without checks.

## The pack lines

In the repo's entry in `repos.yaml`:

```yaml
repos:
  - name: handbook
    path: repos/handbook
    pr_checks: none
    pr_checks_reason: the repo holds documents only; review is the check
```

- `pr_checks` takes one value, `none`. Leave it out for a repo that runs checks.
- `pr_checks_reason` is required with it, and is not allowed without it. It is any non-empty text.

A pack without the two keys behaves as before.

## The script contract

There is no script. `kernel/cockpitlib/repo_checks.py` reads the declaration, and these places use it:

- **The CI watch** (`ci_watch.py`). A commit of a declared repo is recorded at once as `none`, settled, with
  `no PR checks on <repo> (repos.yaml pr_checks: none): <reason>` as its summary. The code host is not asked about it.
  If you take the declaration back, the commit is read again like any other.
- **An approval that is a stage of a sequence** (`sequence.py`). It no longer waits for CI on a declared repo.
- **Submitting an APPROVE** (`publish.py`). The live check read is skipped and the review is submitted. The receipt
  keeps the line above under `ci`.
- **Plugins.** `cockpitlib.plugin_api.repo_checks(repo, pack=None)` returns `{repo, checks, reason}`. `checks` is
  `none` for a declared repo and `expected` for any other; `reason` is the pack's text, or `''`. `repo` may be the
  repos.yaml name, its label, the code host's `owner/name`, or a short name that matches one repo. A name that matches
  no repo, or several, raises `CockpitError`.

Without the declaration, a commit with no checks waits as before:

- The CI watch records it as `waiting`, then, after `hours.no_ci_minutes`, as `none`.
- An APPROVE is refused while no check has reported.
- A stage waiting for CI says it is waiting.

Each of these now also says that the repo has reported no checks, and that `pr_checks: none` with `pr_checks_reason`
declares a repo that runs none.

## A copy-paste example

`repos.yaml`:

```yaml
repos:
  - name: api
    path: repos/api
    gates: ["make test"]
  - name: handbook
    path: repos/handbook
    pr_checks: none
    pr_checks_reason: documents only, no CI on pull requests
```

From a plugin:

```python
from cockpitlib import plugin_api as api

api.require(1)
said = api.repo_checks("handbook")
if said["checks"] == "none":
    note = f"CI satisfied: {said['reason']}"
```

## How to test it

```sh
cockpit pack check                              # a reason without pr_checks, or the reverse, is refused
cockpit pack explain repos.yaml:repos[].pr_checks
cockpit watch-ci                                # a push to the declared repo is recorded as none, with the reason
```

Then open the pushed intent in the Outbox: its CI line shows the reason.
