# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Whether a repo runs checks on its pull requests, as the pack declares it.

A repo with no CI on pull requests is declared in its repos.yaml entry: `pr_checks: none` with a required
`pr_checks_reason`. Every place that waits on or judges a commit's checks (the CI watch, an approval that waits for
green CI, the submit of an APPROVE) then counts CI as satisfied for that repo and says so with the reason: never
silently. Without the declaration nothing changes: a commit with no checks waits as it always did, and what waits says
that the repo reported no checks and how to declare it.
"""

NONE = "none"
EXPECTED = "expected"


def _entries(pack) -> list:
    return [
        repo
        for repo in (((pack or {}).get("repos") or {}).get("repos") or [])
        if isinstance(repo, dict) and repo.get("name")
    ]


def entry(pack, repo: str) -> dict:
    """The repos.yaml entry a repo name stands for: its name; the forge's owner/name of it; its label; else the one repo
    whose name starts with it and a dot. {} when none, or several, match."""
    name = str(repo or "").strip()
    repos = _entries(pack)
    for wanted in (name, name.rsplit("/", 1)[-1]):
        exact = [item for item in repos if str(item["name"]) == wanted]
        labelled = [item for item in repos if str(item.get("label") or "") == wanted]
        prefixed = [item for item in repos if str(item["name"]).startswith(wanted + ".")]
        match = exact or labelled or prefixed
        if wanted and len(match) == 1:
            return match[0]
    return {}


def declared(pack, repo: str) -> dict:
    """{repo, checks, reason}: checks is `none` when the pack declares the repo runs no checks on pull requests (reason:
    the pack's pr_checks_reason), else `expected` (reason ''). repo is the repos.yaml name, '' when none matches."""
    found = entry(pack, repo)
    if found.get("pr_checks") == NONE:
        return {"repo": str(found["name"]), "checks": NONE, "reason": str(found.get("pr_checks_reason") or "").strip()}
    return {"repo": str(found.get("name") or ""), "checks": EXPECTED, "reason": ""}


def reason(pack, repo: str) -> str:
    """The pack's reason for a repo it declares to run no checks on pull requests; '' for any other repo."""
    said = declared(pack, repo)
    return said["reason"] if said["checks"] == NONE else ""


def satisfied(pack, repo: str) -> str:
    """The line that stands for green CI on a repo declared to run no checks; '' when the repo is not declared."""
    why = reason(pack, repo)
    return f"no PR checks on {declared(pack, repo)['repo']} (repos.yaml pr_checks: none): {why}" if why else ""


def how_to_declare(repo: str) -> str:
    """What a row waiting for checks that never came says: the repo reported none, and how a pack declares that."""
    name = str(repo or "").rsplit("/", 1)[-1] or "the repo"
    return (
        f"{name} has reported no checks on this commit; if it runs no CI on pull requests, declare it in its repos.yaml "
        "entry (`pr_checks: none` with `pr_checks_reason: <why>`) and CI counts as satisfied with that reason"
    )
