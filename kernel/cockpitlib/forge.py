"""The forge, as the human's own `gh` login: REST and GraphQL through `gh api`, bodies as JSON files.

A dry run still reads (so what it prints carries real ids) and records every write instead of sending it.
"""
import json
import os
import subprocess
import tempfile

from .errors import CockpitError
from .pack import forge_org

THREADS = ("query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){pullRequest(number:$n){reviewThreads(first:100)"
           "{nodes{id isResolved isOutdated comments(first:100){nodes{databaseId url createdAt author{login}}}}}}}}")
RESOLVE = "mutation($id:ID!){resolveReviewThread(input:{threadId:$id}){thread{isResolved}}}"
ADD_THREAD = ("mutation($review:ID!,$path:String!,$body:String!,$line:Int!,$side:DiffSide){addPullRequestReviewThread(input:"
              "{pullRequestReviewId:$review,path:$path,body:$body,line:$line,side:$side}){thread{id comments(first:1){nodes{databaseId}}}}}")
READY = "mutation($id:ID!){markPullRequestReadyForReview(input:{pullRequestId:$id}){pullRequest{isDraft}}}"
GREEN = ("success", "skipped", "neutral")


class Forge:
    def __init__(self, pack, dry_run: bool = False, runner=None):
        forge = (pack or {}).get("forge") or {}
        self.org = forge.get("org") or forge_org(pack) or ""
        self.human_login = forge.get("human_login") or ""
        self.dry_run = dry_run
        self.runner = runner or subprocess.run
        self.writes = []
        self._me = ""

    def _gh(self, args, body=None):
        path = ""
        if body is not None:
            handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
            json.dump(body, handle)
            handle.close()
            path = handle.name
            args = [*args, "--input", path]
        try:
            done = self._paced(["gh", "api", *args])
        except OSError as exc:
            raise CockpitError(f"gh: {exc}") from exc
        finally:
            if path:
                os.unlink(path)
        if done.returncode != 0:
            raise CockpitError(f"gh api {' '.join(args[:3])}: {(done.stderr or done.stdout or 'failed').strip()[-300:]}")
        text = (done.stdout or "").strip()
        try:
            return json.loads(text) if text else {}
        except ValueError:
            return text

    def _paced(self, argv):
        """Run gh. GitHub's secondary rate limit refuses a burst with a 403 that names scraping or the secondary limit,
        with the hourly quota untouched, and asks for a pause of a minute or more. One new try after a few seconds
        settles a short burst. A second refusal starts a pause every cockpit process keeps (the watches, the lanes'
        commands, a publish): until it is over a call fails at once and says when to try again, instead of asking
        GitHub again and keeping the limit alive. The Desktop gives a request thirty seconds, so a publish answers
        well inside that (2026-11-17: three waits of 31 s in all read as "Timed out connecting to Hermes backend")."""
        until = self._pause_until()
        if until > self.clock():
            raise CockpitError(self._pause_said(until))
        done = self.runner(argv, capture_output=True, text=True, check=False)
        if not self._refused(done):
            return done
        self.pause(self.retry_after)
        done = self.runner(argv, capture_output=True, text=True, check=False)
        if not self._refused(done):
            return done
        until = self.clock() + self.pause_seconds
        self._set_pause(until)
        raise CockpitError(self._pause_said(until))

    @staticmethod
    def _refused(done) -> bool:
        said = f"{done.stderr or ''}{done.stdout or ''}".lower()
        return done.returncode != 0 and "403" in said and ("secondary rate limit" in said or "scraping github" in said)

    @staticmethod
    def _pause_said(until: float) -> str:
        import time
        return ("GitHub is refusing requests for a moment (its secondary rate limit, not the hourly quota): "
                f"try again after {time.strftime('%H:%M:%S', time.localtime(until))}")

    @staticmethod
    def _pause_file() -> str:
        from .paths import watch_dir
        return os.path.join(watch_dir(), "forge-pause.json")

    def _pause_until(self) -> float:
        try:
            return float(json.load(open(self._pause_file(), encoding="utf-8")).get("until") or 0)
        except Exception:   # noqa: BLE001 - no file, no workspace bound, or a damaged file: no pause is known
            return 0.0

    def _set_pause(self, until: float) -> None:
        try:
            path = self._pause_file()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            json.dump({"until": until}, open(path, "w", encoding="utf-8"))
        except Exception:   # noqa: BLE001 - the pause is advice to the other processes; this call still says it
            pass

    retry_after = 4       # seconds before the one new try
    pause_seconds = 90    # how long every process leaves GitHub alone after a second refusal
    pause = staticmethod(__import__("time").sleep)
    clock = staticmethod(__import__("time").time)

    def repo(self, name: str) -> str:
        return name if "/" in name else f"{self.org}/{name}"

    def get(self, path: str):
        return self._gh([path])

    def get_if_changed(self, path: str, etag: str = "") -> dict:
        """A conditional read: {changed, etag, body}. An unchanged answer (304) is not counted against the rate limit, so
        a watcher can ask every pass; `gh` exits 1 on it, so the status line decides."""
        args = ["-i", path, *(["-H", f"If-None-Match: {etag}"] if etag else [])]
        try:
            done = self._paced(["gh", "api", *args])
        except OSError as exc:
            raise CockpitError(f"gh: {exc}") from exc
        head, _, text = (done.stdout or "").replace("\r\n", "\n").partition("\n\n")
        status = (head.split("\n", 1)[0].split() + ["", ""])[1]
        if status == "304":
            return {"changed": False, "etag": etag, "body": None}
        if done.returncode != 0:
            raise CockpitError(f"gh api {path}: {(done.stderr or done.stdout or 'failed').strip()[-300:]}")
        found = next((line.split(":", 1)[1].strip() for line in head.split("\n") if line.lower().startswith("etag:")), "")
        try:
            body = json.loads(text) if text.strip() else {}
        except ValueError:
            body = text
        return {"changed": True, "etag": found, "body": body}

    def write(self, method: str, path: str, body=None):
        self.writes.append({"method": method, "path": path, "body": body})
        if self.dry_run:
            return {"dry_run": True}
        return self._gh([path, "--method", method], body if body is not None else {})

    def graphql(self, query: str, variables: dict, write: bool = False):
        if write:
            self.writes.append({"method": "GRAPHQL", "path": "graphql", "body": variables})
            if self.dry_run:
                return {"dry_run": True}
        found = self._gh(["graphql"], {"query": query, "variables": variables})
        if isinstance(found, dict) and found.get("errors"):
            raise CockpitError(f"graphql: {found['errors'][0].get('message')}")
        return (found or {}).get("data") or {}

    def me(self) -> str:
        if not self._me:
            self._me = self.human_login or str((self.get("user") or {}).get("login") or "")
        return self._me

    def url(self, repo: str, number=None) -> str:
        base = f"https://github.com/{self.repo(repo)}"
        return f"{base}/pull/{number}" if number else base

    # pull requests
    def pr(self, repo: str, number) -> dict:
        return self.get(f"repos/{self.repo(repo)}/pulls/{number}") or {}

    def pr_for_head(self, repo: str, head: str, base: str = "") -> dict:
        owner = self.repo(repo).split("/")[0]
        query = f"repos/{self.repo(repo)}/pulls?state=open&head={owner}:{head}" + (f"&base={base}" if base else "")
        found = self.get(query) or []
        return found[0] if isinstance(found, list) and found else {}

    def labels(self, repo: str, number) -> list:
        return sorted(row["name"] for row in self.get(f"repos/{self.repo(repo)}/issues/{number}/labels") or [])

    def checks(self, repo: str, sha: str) -> list:
        """What is not green on that commit: '<name>: <state>' for each check still running or failed."""
        bad = []
        runs = (self.get(f"repos/{self.repo(repo)}/commits/{sha}/check-runs") or {}).get("check_runs") or []
        for run in runs:
            state = run.get("conclusion") or run.get("status") or ""
            if run.get("status") != "completed" or str(run.get("conclusion")).lower() not in GREEN:
                bad.append(f"{run.get('name')}: {state}")
        statuses = (self.get(f"repos/{self.repo(repo)}/commits/{sha}/status") or {}).get("statuses") or []
        for status in statuses:
            if status.get("state") != "success":
                bad.append(f"{status.get('context')}: {status.get('state')}")
        if not runs and not statuses:
            bad.append("no checks reported")
        return bad

    def threads(self, repo: str, number) -> list:
        owner, name = self.repo(repo).split("/", 1)
        data = self.graphql(THREADS, {"o": owner, "r": name, "n": int(number)})
        return (((data.get("repository") or {}).get("pullRequest") or {}).get("reviewThreads") or {}).get("nodes") or []
