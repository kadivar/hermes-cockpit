"""Draft a pack without publishing, pushing, or deleting workspace records."""
import os
import re
import shutil

import yaml

from .errors import CockpitError
from .paths import hermes_home

SECRET = re.compile(r"AKIA[0-9A-Z]{8}|-----BEGIN |password\s*=\s*\S+|api[_-]?key\s*[:=]\s*\S+", re.I)


def secrets_scan(text: str) -> str:
    match = SECRET.search(text or "")
    return match.group(0)[:12] if match else ""


def discover(workspace: str, skill_dirs=None) -> dict:
    """Read-only. skill_dirs are absolute paths the human named, plus SKILL.md trees inside the workspace."""
    dirs = []
    for folder in skill_dirs or []:
        if os.path.isabs(folder) and os.path.isdir(folder):
            dirs.append(os.path.realpath(folder))
    for dirpath, _dirnames, filenames in os.walk(workspace):
        if "SKILL.md" in filenames:
            parent = os.path.dirname(dirpath)
            if os.path.basename(os.path.dirname(parent)) in ("skills",) or os.path.basename(parent) == "skills":
                root = parent if os.path.basename(parent) == "skills" else os.path.dirname(parent)
                # SKILL.md lives at <skills>/<name>/SKILL.md
                skills_root = os.path.dirname(dirpath)
                if skills_root not in dirs:
                    dirs.append(os.path.realpath(skills_root))
    repos = []
    for name in sorted(os.listdir(workspace)):
        path = os.path.join(workspace, name)
        if os.path.isdir(os.path.join(path, ".git")):
            repos.append({"name": name, "path": name, "base": "main", "gates": []})
    router = ""
    for name in ("AGENTS.md", "CLAUDE.md"):
        if os.path.isfile(os.path.join(workspace, name)):
            router = name
            break
    cursor_skills = os.path.join(workspace, ".cursor", "skills")
    if os.path.isdir(cursor_skills) and os.path.realpath(cursor_skills) not in dirs:
        dirs.insert(0, os.path.realpath(cursor_skills))
    mcp = os.path.isfile(os.path.join(workspace, ".cursor", "mcp.json"))
    parent = os.path.dirname(os.path.realpath(workspace))
    add_dirs = [parent] if parent and parent != os.path.realpath(workspace) else []
    return {
        "skills_dir": dirs,
        "repos": repos,
        "name": os.path.basename(workspace) or "workspace",
        "router": router,
        "agent": {
            "home": os.path.realpath(workspace),
            "add_dirs": add_dirs,
            "args": ["--approve-mcps"] if mcp else [],
        },
    }


def draft(discovery, dest: str) -> list:
    """Write a pack under dest. A planted secret aborts and removes the files this call wrote."""
    os.makedirs(dest, exist_ok=True)
    written = []
    blob = yaml.safe_dump(discovery)
    hit = secrets_scan(blob)
    if hit:
        shutil.rmtree(dest, ignore_errors=True)
        raise CockpitError("secret in draft")
    pack = {
        "name": discovery.get("name") or "workspace",
        "board": discovery.get("name") or "workspace",
        "github_org": str(discovery.get("github_org") or "example"),
        "jira_url": str(discovery.get("jira_url") or "https://jira.example.test"),
        "jira_project": str(discovery.get("jira_project") or "PROJECT"),
        "skills_dir": discovery["skills_dir"],
        "seats": {"slots": 0, "intake": 1, "reviewer": 1, "analyst": 1},
        "slot_provider": "none",
        "providers": {
            "judgment": {"hermes_provider": "fixture-a", "model": "fixture-large"},
            "worker": {"hermes_provider": "fixture-b", "model": "fixture-fast"},
            "advisor": {"hermes_provider": "fixture-a", "model": "fixture-large"},
            "coding": {"command": ["true"], "display_name": "Chat"},
        },
        "roles": {
            "intake": "judgment", "worker": "worker", "tester": "worker",
            "reviewer": "judgment", "analyst": "worker", "gatekeeper": "judgment", "advisor": "advisor",
        },
        "agent": discovery.get("agent") or {"home": "", "add_dirs": [], "args": []},
    }
    supplied = discovery.get("skills") if isinstance(discovery.get("skills"), dict) else {}
    kickoff = supplied.get("kickoff") if isinstance(supplied.get("kickoff"), dict) else {}
    intent = supplied.get("intent") if isinstance(supplied.get("intent"), dict) else {}
    skills = {"kickoff": kickoff, "intent": intent}
    if discovery.get("router"):
        skills["router"] = discovery["router"]
    files = {
        "pack.yaml": yaml.safe_dump(pack, sort_keys=False),
        "repos.yaml": yaml.safe_dump({"repos": discovery.get("repos") or []}),
        "skills.yaml": yaml.safe_dump(skills, sort_keys=False),
        "egress.yaml": yaml.safe_dump({"terminal_deny": [], "production_hosts": [], "sacred": [], "infra_paths": [], "destructive_http": []}),
        "staging.yaml": yaml.safe_dump({"origins": {"app": ""}}),
    }
    for name, text in files.items():
        if secrets_scan(text):
            for done in written:
                os.remove(done)
            raise CockpitError("secret in draft")
        path = os.path.join(dest, name)
        open(path, "w", encoding="utf-8").write(text)
        written.append(path)
    return written


def journal(workspace: str) -> str:
    path = os.path.join(workspace, "cockpit-pack", "_migrate")
    os.makedirs(path, exist_ok=True)
    return path


def rollback(snapshot: str, home: str = "") -> list:
    """Restore config.yaml, profiles, and the board export from a snapshot. Refuses to guess."""
    home = home or hermes_home()
    if not snapshot or not os.path.isdir(snapshot):
        raise CockpitError("snapshot missing; refusing to guess")
    restored = []
    config = os.path.join(snapshot, "config.yaml")
    if os.path.isfile(config):
        target = os.path.join(home, "config.yaml")
        os.makedirs(home, exist_ok=True)
        shutil.copy(config, target)
        restored.append(target)
    profiles = os.path.join(snapshot, "profiles")
    if os.path.isdir(profiles):
        dest = os.path.join(home, "profiles")
        if os.path.isdir(dest):
            shutil.rmtree(dest)
        shutil.copytree(profiles, dest)
        restored.append(dest)
    kanban = os.path.join(snapshot, "kanban")
    if os.path.isdir(kanban):
        dest = os.path.join(home, "kanban")
        if os.path.isdir(dest):
            shutil.rmtree(dest)
        shutil.copytree(kanban, dest)
        restored.append(dest)
    binding_src = os.path.join(snapshot, "cockpit.yaml")
    binding = os.path.join(home, "cockpit.yaml")
    if os.path.isfile(binding_src):
        os.makedirs(home, exist_ok=True)
        shutil.copy(binding_src, binding)
        restored.append(binding)
    elif os.path.isfile(binding):
        os.remove(binding)
        restored.append("binding-removed")
    return restored
