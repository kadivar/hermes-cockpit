"""Health of a bound workspace. A red doctor is a failed setup."""
import os
import re

from .egress import check
from .lanes import seats_from
from .pack import extra_plugins_for, plugin_root, seat_skills_for
from .paths import hermes_home
from .setup import CRON_JOBS, calls_tools, cron_home, cron_plan, gateway_status, plugin_enabled, plugin_present, profile_dir, registered_jobs


# The Hermes minor versions whose hook, board, delegation, and config shapes this plugin was checked against
# (recorded under tests/contract). A newer Hermes may change them, so doctor asks for a check before trusting it:
# a newer minor is accepted, with a note, only when a live probe of its hooks answers the recorded shapes (hookprobe).
HERMES_VERIFIED = ("0.22", "0.23")


VERSION_TIMEOUT = 180   # a fresh Hermes home prepares its runtime on the first call


def hermes_check() -> dict:
    """{problem, note} about the running Hermes's version. The problem fails doctor: no Hermes, an unreadable version,
    one older than (or between) the versions this plugin was checked against, a newer major, or a newer minor whose
    live hook probe did not pass or could not run. The note does not fail it: a newer minor whose hooks answered the
    recorded shapes is accepted and says so; a probe that did not pass says why."""
    import shutil
    import subprocess
    hermes = shutil.which("hermes")
    if not hermes:
        return {"problem": "hermes not found", "note": ""}
    try:
        done = subprocess.run([hermes, "--version"], capture_output=True, text=True, timeout=VERSION_TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        return {"problem": f"hermes --version did not answer within {VERSION_TIMEOUT} s", "note": ""}
    match = re.search(r"v(\d+)\.(\d+)\.(\d+)", done.stdout or "")
    if not match:
        return {"problem": "hermes version unreadable", "note": ""}
    minor = f"{match.group(1)}.{match.group(2)}"
    if minor in HERMES_VERIFIED:
        return {"problem": "", "note": ""}
    version = match.group(0)[1:]
    unchecked = f"hermes {version} is not a version this plugin was checked against ({', '.join(HERMES_VERIFIED)})"
    newest = max(tuple(int(part) for part in known.split(".")) for known in HERMES_VERIFIED)
    if int(match.group(1)) != newest[0] or int(match.group(2)) < newest[1]:
        return {"problem": unchecked, "note": ""}   # older, or another major: no probe makes up for that
    from .hookprobe import probe
    why = probe()
    if why:
        return {"problem": unchecked, "note": f"hermes {version}: the live hook probe did not pass, so the version stays unaccepted: {why}"}
    return {"problem": "", "note": f"hermes {version} is newer than the versions this plugin was checked against ({', '.join(HERMES_VERIFIED)}): "
                                   "its hooks answered the recorded shapes in a live probe, so doctor accepts it (the board, "
                                   "delegation and config shapes were not probed)"}


def hermes_version_problem() -> str:
    """Empty when the running Hermes is a version this plugin was checked against, or a newer minor whose hooks passed
    the live probe."""
    return hermes_check()["problem"]


def notes(pack) -> list:
    """Lines doctor prints that do not fail it: what it accepted on a live check, or why a live check did not pass."""
    note = hermes_check()["note"]
    return [note] if note else []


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


def last_providers(home, count: int = 2) -> list:
    """[(provider, started_at)] of this home's latest root sessions, newest first: a delegated child may run elsewhere.

    Empty when there are none or the database is unreadable. A `custom` provider is stored without its name, so it
    says nothing about which plugin ran.
    """
    import sqlite3
    path = os.path.join(home, "state.db")
    if not os.path.isfile(path):
        return []
    try:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            columns = {row[1] for row in connection.execute("pragma table_info(sessions)")}
            if not {"billing_provider", "started_at"} <= columns:
                return []
            root = " and parent_session_id is null" if "parent_session_id" in columns else ""
            rows = connection.execute("select billing_provider, started_at from sessions where started_at is not null "
                                      f"and billing_provider is not null and billing_provider != ''{root} order by started_at desc limit ?", (count,)).fetchall()
        finally:
            connection.close()
    except sqlite3.Error:
        return []
    return [(str(provider), float(started or 0)) for provider, started in rows]


def provider_drift(home, configured: str):
    """The provider this home's last two root sessions both ran on when it is not the configured one, else "".

    Two plugins can claim one provider id; the loser's seats then run on the other plugin with no error anywhere. One
    session on another provider is a fallback or a /model switch, so it takes two in a row since the config was written.
    """
    config = os.path.join(home, "config.yaml")
    want = str(configured or "").strip().lower()
    if not want or want.startswith("custom") or not os.path.isfile(config):
        return ""
    rows = last_providers(home)
    if len(rows) < 2 or any(started <= os.path.getmtime(config) for _provider, started in rows):
        return ""
    used = {provider.strip().lower() for provider, _started in rows}
    if len(used) != 1 or want in used or any(name.startswith("custom") for name in used):
        return ""
    return rows[0][0]


def _dependencies(plugin) -> list:
    """The requirement strings a provider plugin declares (python_dependencies, or Hermes's pip_dependencies)."""
    import yaml
    try:
        meta = yaml.safe_load(open(os.path.join(plugin["path"], "plugin.yaml"), encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return []
    if not isinstance(meta, dict):
        return []
    return [str(item).strip() for key in ("python_dependencies", "pip_dependencies") for item in meta.get(key) or [] if str(item).strip()]


def _same_provider(configured: str, used: str) -> bool:
    """Hermes resolves an alias (claude, say) to its canonical id when it records the session; ask it whether two names are
    one provider. When Hermes cannot answer, they are taken as different."""
    from .hermesrt import run_helper
    try:
        found = (run_helper("plugins", {"ops": [{"op": "canonical", "names": [configured, used]}]}).get("results") or [{}])[0]
    except Exception:
        return False
    return isinstance(found, dict) and "error" not in found and bool(found.get(configured)) and found.get(configured) == found.get(used)


def provider_problems(pack) -> list:
    """A seat runs on the provider its config names, and its provider plugins' dependencies are installed where Hermes runs.
    A provider whose dependency is missing fails only when a card first reaches it."""
    from .hermesrt import run_helper
    from .setup import _config_data
    problems = []
    for names in seats_from(pack).values():
        for lane in names:
            folder = profile_dir(lane)
            configured = str((_config_data(folder).get("model") or {}).get("provider") or "")
            used = provider_drift(folder, configured)
            if used and _same_provider(configured, used):
                used = ""
            if used:
                problems.append(f"{lane} ran its last two sessions on provider {used}, configured {configured}: "
                                f"another provider plugin may claim {configured}")
    wanted = sorted({requirement for plugin in (pack.get("extra_plugins") or []) if plugin["provider"]
                     for requirement in _dependencies(plugin)})
    if not wanted:
        return problems
    try:
        found = (run_helper("plugins", {"ops": [{"op": "installed", "requirements": wanted}]}).get("results") or [{}])[0]
    except Exception as exc:
        return [*problems, f"provider dependencies not checked: {exc}"]
    if not isinstance(found, dict) or "error" in found:
        return [*problems, f"provider dependencies not checked: {found}"]
    return [*problems, *(f"Hermes's environment lacks {requirement}, a provider plugin's dependency"
                         for requirement in wanted if found.get(requirement) is False)]


def host_problems(pack) -> list:
    """production_hosts refuses a production URL. A pattern anchored to hosts has no sample to derive, so a pack with
    egress host_probes says which commands must be refused and which must pass (a repo folder named like a host)."""
    egress = pack.get("egress") or {}
    hosts = egress.get("production_hosts") or []
    if not hosts:
        return ["egress production_hosts is empty"]
    probes = egress.get("host_probes") or {}
    if not probes:
        sample = str(hosts[0]).replace("\\.", ".")
        return [] if check(f"curl https://{sample}", production_hosts=hosts) else ["production host NOT blocked"]
    problems = [f"production host NOT blocked: {command}" for command in probes.get("refused") or []
                if not check(command, production_hosts=hosts)]
    problems += [f"production_hosts refuses a command it must allow: {command}" for command in probes.get("allowed") or []
                 if check(command, production_hosts=hosts)]
    return problems


def run(pack) -> list:
    """Return problem strings. Empty means green."""
    from .pack import spelling_conflicts
    from .prompts import problems as prompt_problems
    problems = [*prompt_problems(pack), *spelling_conflicts(pack)]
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
    problems.extend(host_problems(pack))
    problems.extend(provider_problems(pack))
    from .setup import cursor_hook_installed, cursor_hooks_path
    if (pack.get("agent") or {}).get("cursor_hooks") and not cursor_hook_installed():
        problems.append(f"cockpit's fence is not in {cursor_hooks_path()} (agent.cursor_hooks): run setup")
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
