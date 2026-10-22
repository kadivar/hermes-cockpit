"""Seed and read the forge stand-in (tests/bin/gh). Test setup only."""
import json
import os


def _root() -> str:
    return os.environ["COCKPIT_ROOT"]


def state() -> dict:
    try:
        return json.load(open(os.path.join(_root(), "fake-gh.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(data: dict) -> None:
    json.dump(data, open(os.path.join(_root(), "fake-gh.json"), "w", encoding="utf-8"), indent=1)


def calls() -> list:
    path = os.path.join(_root(), "fake-gh-calls.jsonl")
    if not os.path.isfile(path):
        return []
    return [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]


def writes() -> list:
    return [call for call in calls() if call["method"] != "GET" and not (call["path"] == "graphql" and "query(" in json.dumps(call["body"]))]


def repo(data: dict, full: str) -> dict:
    return data.setdefault("repos", {}).setdefault(full, {"pulls": {}, "labels": [], "checks": {}, "runs": {}})


def setup(me: str = "human", labels=None, repos=()) -> dict:
    data = state()
    data["me"] = me
    for full in repos:
        repo(data, full)["labels"] = list(labels or [])
    save(data)
    return data


def head(full: str, branch: str, sha: str) -> None:
    """The commit a branch points at on the forge, for a PR opened on it."""
    data = state()
    data.setdefault("heads", {})[f"{full}:{branch}"] = sha
    save(data)


def pull(full: str, number: int, head_ref: str, sha: str, base: str = "main", title: str = "", body: str = "", draft=False) -> dict:
    data = state()
    found = {"number": number, "title": title, "body": body, "draft": draft, "head": {"ref": head_ref, "sha": sha}, "base": {"ref": base},
             "state": "open", "node_id": f"PR_{number}", "html_url": f"https://github.com/{full}/pull/{number}", "labels": [],
             "assignees": [], "issue_comments": [], "reviews": {}, "review_comments": {}, "threads": [], "files": []}
    repo(data, full)["pulls"][str(number)] = found
    save(data)
    return found


def thread(full: str, number: int, comment_id: int, author: str, body: str = "nit", resolved=False, replies=()) -> str:
    """A review thread opened by someone, with later replies [(author, body)]."""
    data = state()
    found = repo(data, full)["pulls"][str(number)]
    ids = [comment_id]
    found["review_comments"][str(comment_id)] = {"id": comment_id, "body": body, "path": "src/a.txt", "line": 1, "user": {"login": author},
                                                "html_url": f"https://github.com/{full}/pull/{number}#discussion_r{comment_id}", "reactions": []}
    for offset, (who, text) in enumerate(replies, 1):
        made = comment_id + offset
        found["review_comments"][str(made)] = {"id": made, "body": text, "user": {"login": who}, "reactions": [],
                                              "html_url": f"https://github.com/{full}/pull/{number}#discussion_r{made}"}
        ids.append(made)
    found["threads"].append({"id": f"PRRT_{comment_id}", "isResolved": resolved, "comments": ids})
    save(data)
    return f"PRRT_{comment_id}"


def checks(full: str, sha: str, runs=(), statuses=()) -> None:
    data = state()
    repo(data, full)["checks"][sha] = {"check_runs": list(runs), "statuses": list(statuses)}
    save(data)


def fail(rule: str, message: str) -> None:
    data = state()
    data.setdefault("fail", {})[rule] = message
    save(data)


def commit(repo: str, branch: str, name: str = "change.txt", text: str = "change\n", email: str = "dev@example.test",
           start: str = "main", message: str = "") -> str:
    """A commit on a branch of the repo's main checkout (made from `start` when new). Its sha."""
    import subprocess
    folder = os.path.join(_root(), "repos", repo)
    run = lambda *args: subprocess.run(["git", "-C", folder, *args], check=True, capture_output=True, text=True).stdout.strip()  # noqa: E731
    current = run("branch", "--show-current")
    exists = subprocess.run(["git", "-C", folder, "rev-parse", "--verify", "-q", f"refs/heads/{branch}"], capture_output=True).returncode == 0
    run("checkout", "-q", branch) if exists else run("checkout", "-q", "-b", branch, start)
    open(os.path.join(folder, name), "w", encoding="utf-8").write(text)
    run("add", name)
    env = {**os.environ, "GIT_AUTHOR_EMAIL": email, "GIT_AUTHOR_NAME": email.split("@")[0], "GIT_COMMITTER_EMAIL": email,
           "GIT_COMMITTER_NAME": email.split("@")[0]}
    subprocess.run(["git", "-C", folder, "commit", "-q", "-m", message or f"change {name}"], check=True, capture_output=True, env=env)
    sha = run("rev-parse", "HEAD")
    run("checkout", "-q", current)
    return sha


def remote(repo: str, branch: str) -> str:
    """The branch's sha on the repo's bare origin, or empty."""
    import subprocess
    done = subprocess.run(["git", "--git-dir", os.path.join(_root(), "remotes", f"{repo}.git"), "rev-parse", "--verify", "-q",
                           f"refs/heads/{branch}"], capture_output=True, text=True)
    return done.stdout.strip()


def run(full: str, run_id: int, sha: str, name: str, status: str = "completed", conclusion: str = "success", attempt: int = 1,
        jobs=()) -> None:
    """A workflow run on a commit; jobs are [{id, name, conclusion, log}]."""
    data = state()
    runs = repo(data, full)["runs"]
    previous = runs.get(str(run_id)) or {}
    runs[str(run_id)] = {**previous, "id": run_id, "name": name, "status": status, "conclusion": conclusion if status == "completed" else None,
                         "run_attempt": attempt, "head_sha": sha, "html_url": f"https://github.com/{full}/actions/runs/{run_id}",
                         "jobs": list(jobs)}
    save(data)
