"""Health of a bound workspace. A red doctor is a failed setup."""
import os

from .egress import check
from .lanes import seats_from
from .pack import extra_plugins_for, plugin_root, seat_skills_for
from .paths import hermes_home
from .setup import CRON_JOBS, calls_tools, cron_home, cron_plan, gateway_status, plugin_enabled, plugin_present, profile_dir, registered_jobs


# The Hermes minor versions whose hook, board, delegation, and config shapes this plugin was checked against
# (recorded under tests/contract). A newer Hermes may change them, so doctor asks for a check before trusting it.
HERMES_VERIFIED = ("0.22",)


VERSION_TIMEOUT = 180   # a fresh Hermes home prepares its runtime on the first call


def hermes_version_problem() -> str:
    """Empty when the running Hermes is a version this plugin was checked against."""
    import re
    import shutil
    import subprocess
    hermes = shutil.which("hermes")
    if not hermes:
        return "hermes not found"
    try:
        done = subprocess.run([hermes, "--version"], capture_output=True, text=True, timeout=VERSION_TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        return f"hermes --version did not answer within {VERSION_TIMEOUT} s"
    match = re.search(r"v(\d+)\.(\d+)\.(\d+)", done.stdout or "")
    if not match:
        return "hermes version unreadable"
    minor = f"{match.group(1)}.{match.group(2)}"
    if minor not in HERMES_VERIFIED:
        return f"hermes {match.group(0)[1:]} is not a version this plugin was checked against ({', '.join(HERMES_VERIFIED)})"
    return ""


COCKPIT = {"name": "cockpit", "provider": False}


def _plugin_problems(name, home, plugins=(COCKPIT,)) -> list:
    """register() runs for a profile only when its plugins/ holds the plugin and its plugins.enabled lists it.

    A provider plugin of the pack needs only its plugins/model-providers/ link.
    """
    problems = []
    for plugin in plugins:
        if not plugin_present(home, plugin["name"], plugin["provider"]):
            problems.append(f"{name} plugins/ lacks {plugin['name']}")
        if not plugin["provider"] and not plugin_enabled(home, plugin["name"]):
            problems.append(f"{name} plugins.enabled lacks {plugin['name']}")
    return problems


def _skill_problems(name, home, skills) -> list:
    return [f"{name} skills/ lacks {skill['name']}" for skill in skills
            if not os.path.isfile(os.path.join(home, "skills", skill["name"], "SKILL.md"))]


def _env_file_problems(pack) -> list:
    """A seat env file holds secrets: it exists, only its owner reads it, and it is outside every git tree."""
    import subprocess
    from .pack import seat_env_files
    problems = []
    for kind in seats_from(pack):
        for path in seat_env_files(pack, kind):
            if not os.path.isfile(path):
                problems.append(f"env file missing {path}")
                continue
            if os.stat(path).st_mode & 0o077:
                problems.append(f"env file {path} is readable by others (chmod 600)")
            done = subprocess.run(["git", "-C", os.path.dirname(path), "rev-parse", "--is-inside-work-tree"],
                                  capture_output=True, text=True, check=False)
            if done.stdout.strip() == "true":
                problems.append(f"env file {path} is inside a git tree")
    return sorted(set(problems))


def _harness_problems(pack, lane, folder, env: str) -> list:
    """Under lanes.browser_session a seat's .env names its own browser-harness home; a seat rendered before the setting
    still shares the machine-wide one until it is re-rendered."""
    from .setup import seat_harness_home
    if seat_harness_home(pack, os.path.join(folder, ".env")) and not any(line.startswith("BH_HOME=") for line in env.splitlines()):
        return [f"{lane} env lacks BH_HOME (lanes.browser_session): cockpit setup --rerender --seat {lane}"]
    return []


def run(pack) -> list:
    """Return problem strings. Empty means green."""
    from .prompts import problems as prompt_problems
    problems = list(prompt_problems(pack))
    if check("git push origin x"):
        pass
    else:
        problems.append("git push NOT blocked")
    if check("gh pr create -t x"):
        pass
    else:
        problems.append("gh pr create NOT blocked")
    if check("git status") :
        problems.append("git status blocked")
    config = os.path.join(hermes_home(), "config.yaml")
    text = open(config, encoding="utf-8").read() if os.path.isfile(config) else ""
    if "auto_decompose: false" not in text:
        problems.append("auto_decompose is not false")
    if "review_dispatch: false" not in text:
        problems.append("review_dispatch is not false")
    board = os.path.join(hermes_home(), "kanban", "boards", pack["board"], "board.json")
    if not os.path.isfile(board):
        problems.append("board metadata missing")
    hook = os.path.join(plugin_root(), "hooks", "egress.py")
    homes = [hermes_home()]
    for names in seats_from(pack).values():
        for lane in names:
            homes.append(profile_dir(lane))
    for home in homes:
        allow = os.path.join(home, "shell-hooks-allowlist.json")
        listed = open(allow, encoding="utf-8").read() if os.path.isfile(allow) else ""
        if hook not in listed:
            problems.append("egress hook not allowlisted")
            break
    for kind, names in seats_from(pack).items():
        for lane in names:
            folder = profile_dir(lane)
            if not os.path.isfile(os.path.join(folder, "config.yaml")):
                problems.append(f"{lane} not applied")
                continue
            problems.extend(_plugin_problems(lane, folder, [COCKPIT, *extra_plugins_for(pack, kind)]))
            problems.extend(_skill_problems(lane, folder, seat_skills_for(pack, kind)))
            env = open(os.path.join(folder, ".env"), encoding="utf-8").read() if os.path.isfile(os.path.join(folder, ".env")) else ""
            if f"COCKPIT_LANE={lane}" not in env:
                problems.append(f"{lane} env lacks COCKPIT_LANE")
            problems.extend(_harness_problems(pack, lane, folder, env))
            memory = os.path.join(folder, "memories", "MEMORY.md")
            if os.path.isfile(memory):
                raw = open(memory, encoding="utf-8").read()
                if "§" not in raw and len(raw) > 600:
                    problems.append(f"{lane} MEMORY.md not writable")
    if calls_tools(hermes_home()):
        problems.extend(_plugin_problems("root", hermes_home()))
    problems.extend(_plugin_problems("root", hermes_home(), extra_plugins_for(pack, "root")))
    hosts = (pack.get("egress") or {}).get("production_hosts") or []
    if not hosts:
        problems.append("egress production_hosts is empty")
    if hosts:
        sample = str(hosts[0]).replace("\\.", ".")
        if not check(f"curl https://{sample}", production_hosts=hosts):
            problems.append("production host NOT blocked")
    staging = os.path.join(pack["_dir"], "staging.yaml")
    if not os.path.isfile(staging):
        problems.append("staging.yaml missing")
    if os.path.isfile(staging):
        import yaml
        origins = (yaml.safe_load(open(staging, encoding="utf-8")) or {}).get("origins") or {}
        if not origins:
            problems.append("staging origins empty")
    repos = (pack.get("repos") or {}).get("repos") or []
    if repos and not any(repo.get("gates") for repo in repos):
        problems.append("no repo gates")
    from .pack import agent_launch
    launch = agent_launch(pack)
    if launch["home"] and not os.path.isdir(launch["home"]):
        problems.append("agent home missing")
    if (pack.get("skills") or {}).get("router") and not os.path.isfile(launch["router"]):
        problems.append("skill router missing")
    problems.extend(_env_file_problems(pack))
    from .helpers import problems as helper_problems
    problems.extend(helper_problems(pack))
    problems.extend(f"plugins.{name}: the plugin is not installed, so its block is not checked" for name in pack.get("_plugins_unchecked") or [])
    from .scrub import locked
    if locked():
        problems.append("vault locked: the scrub index lacks logins added since (cockpit vault index)")
    from .vault import needs_seal
    if needs_seal():
        problems.append("vault key not sealed")
    from .resume import hook_installed, hook_registered
    if not hook_installed():
        problems.append("resume hook missing")
    if not hook_registered():
        problems.append("resume hook not registered")
    from .setup import seat_drift
    problems.extend(seat_drift(pack))
    if gateway_status() not in ("running", "stopped"):
        problems.append("gateway state unreadable")
    for name, _schedule, script in CRON_JOBS:
        if not os.path.isfile(os.path.join(cron_home(pack, name), "scripts", script)):
            problems.append(f"{name} script missing")
    version = hermes_version_problem()
    if version:
        problems.append(version)
    for action in cron_plan(registered_jobs(pack), pack):
        if action["op"] == "create":
            problems.append(f"{action['name']} cron not registered")
            continue
        if action["op"] == "remove":
            problems.append(f"{action['name']} cron is registered but the pack turns it off: run setup")
            continue
        problems.append(f"{action['name']} cron schedule differs")
    from .setup import desktop_copy_stale
    stale = desktop_copy_stale()
    if stale:
        problems.append(stale)
    return problems
