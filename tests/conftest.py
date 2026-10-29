import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACK = os.path.join(ROOT, "packs", "acme", "pack.yaml")


@pytest.fixture
def env(tmp_path, monkeypatch):
    # Every repo a test makes starts on main, the fixtures' base branch, whatever this machine's git defaults to.
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "init.defaultBranch")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "main")
    workspace = tmp_path / "ws"
    root = tmp_path / "root"
    home = tmp_path / "hermes"
    workspace.mkdir()
    (workspace / "homes" / "acme").mkdir(parents=True)
    (workspace / "homes" / "bravo").mkdir(parents=True)
    for name in ("api", "web", "ledger", "site"):   # acme's repos and bravo's
        repo = root / "repos" / name
        repo.mkdir(parents=True)
        subprocess.run(["git", "init", str(repo)], check=True, capture_output=True)
        env = os.environ.copy()
        env["GIT_AUTHOR_NAME"] = "Dev"
        env["GIT_AUTHOR_EMAIL"] = "dev@example.test"
        env["GIT_COMMITTER_NAME"] = "Dev"
        env["GIT_COMMITTER_EMAIL"] = "dev@example.test"
        (repo / "README").write_text("hello\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "README"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-m", "init"], check=True, capture_output=True, env=env)
        # Each repo has a bare origin, as a forge would, so pushes and their read-backs are real git.
        remote = root / "remotes" / f"{name}.git"
        subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", str(remote)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "push", "-q", "origin", "main"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "fetch", "-q", "origin"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.email", "dev@example.test"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.name", "Dev"], check=True, capture_output=True)
    home.mkdir()
    (home / "known-providers").write_text("fixture-a\nfixture-b\n", encoding="utf-8")
    monkeypatch.setenv("COCKPIT_WORKSPACE", str(workspace))
    monkeypatch.setenv("COCKPIT_ROOT", str(root))
    monkeypatch.setenv("COCKPIT_HERMES_HOME", str(home))
    monkeypatch.setenv("COCKPIT_PACK", PACK)
    monkeypatch.setenv("COCKPIT_WT", str(root / "wt"))
    monkeypatch.setenv("COCKPIT_CURSOR_HOOKS", str(tmp_path / "cursor" / "hooks.json"))
    monkeypatch.setenv("COCKPIT_VOLUMES", str(root / "volumes"))
    monkeypatch.setenv("COCKPIT_HUMAN", "1")
    gnupg = home / "gnupg-none"; gnupg.mkdir(mode=0o700)   # the tests never read the machine's keyring: an unsealed vault is the start state
    monkeypatch.setenv("GNUPGHOME", str(gnupg))
    monkeypatch.setenv("COCKPIT_CHAT_ARGV", "/bin/echo cockpit-chat")
    monkeypatch.setenv("PATH", os.path.join(ROOT, "tests", "bin") + os.pathsep + os.environ.get("PATH", ""))
    monkeypatch.delenv("COCKPIT_LANE", raising=False)
    return {"workspace": workspace, "root": root, "home": home}


@pytest.fixture
def jira(monkeypatch):
    """The tracker stand-in on a local port; the pack's tracker reads it with credentials from this shell."""
    from tests.fakejira import Jira, serve
    found = Jira()
    url, stop = serve(found)
    found.url = url
    import cockpitlib.tracker as tracker
    real = tracker._config
    monkeypatch.setattr(tracker, "_config", lambda pack: {**real(pack), "url": url})
    for name in ("ACME_TRACKER_EMAIL", "NORTH_TICKETS_USER"):
        monkeypatch.setenv(name, "human@example.test")
    for name in ("ACME_TRACKER_TOKEN", "NORTH_TICKETS_KEY"):
        monkeypatch.setenv(name, "token-1")
    yield found
    stop()
