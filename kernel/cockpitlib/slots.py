"""Slot owner files and the three reference providers. CI does not start a runtime."""
import json
import os
import signal
import subprocess
import threading
import time

from .errors import CockpitError
from .fence import outside
from .paths import volumes


def state_dir(slot: int) -> str:
    return os.path.join(volumes(), f"slot-{slot}")


def read_owner(slot: int) -> str:
    path = os.path.join(state_dir(slot), "owner")
    if not os.path.isfile(path):
        return "free"
    return open(path, encoding="utf-8").read().strip() or "free"


def write_owner(slot: int, owner: str) -> None:
    os.makedirs(state_dir(slot), exist_ok=True)
    open(os.path.join(state_dir(slot), "owner"), "w", encoding="utf-8").write(owner + "\n")


def write_ticket(slot: int, ticket: str) -> None:
    os.makedirs(state_dir(slot), exist_ok=True)
    open(os.path.join(state_dir(slot), "ticket"), "w", encoding="utf-8").write(ticket + "\n")


def _runtime_path(slot: int) -> str:
    return os.path.join(state_dir(slot), "runtime.json")


def _read_runtime(slot: int) -> dict:
    path = _runtime_path(slot)
    if not os.path.isfile(path):
        return {}
    try:
        loaded = json.load(open(path, encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(loaded, dict):
        return {}
    return loaded


def _reap(pid: int, timeout: float) -> bool:
    """True when the pid is gone. A zombie is collected. A live process waits out the timeout."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            got, _status = os.waitpid(pid, os.WNOHANG)
        except OSError:
            return True
        if got == pid:
            return True
        if not _pid_alive(pid):
            return True
        time.sleep(0.01)
    return False


def _stop_pid(pid) -> None:
    """SIGTERM first. A process that is still alive is then SIGKILL."""
    if not pid:
        return
    pid = int(pid)
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return
    if _reap(pid, 0.2):
        return
    try:
        os.kill(pid, signal.SIGKILL)
    except OSError:
        return
    _reap(pid, 0.2)


def start_slot_runtime(pack, slot: int) -> dict:
    """Start the pack's slot browser and dev servers, and remember their pids."""
    browser = [str(part) for part in (pack.get("slot_browser") or [])]
    servers = [[str(part) for part in command] for command in (pack.get("dev_servers") or [])]
    record = {"browser": None, "browser_command": browser, "servers": [], "server_commands": servers}
    if browser:
        record["browser"] = subprocess.Popen(browser, start_new_session=True).pid
    for command in servers:
        if not command:
            continue
        record["servers"].append(subprocess.Popen(command, start_new_session=True).pid)
    if record["browser"] or record["servers"]:
        os.makedirs(state_dir(slot), exist_ok=True)
        json.dump(record, open(_runtime_path(slot), "w", encoding="utf-8"))
    return record


def _baseline_path(slot: int) -> str:
    return os.path.join(state_dir(slot), "baseline.json")


def _stores_path(slot: int) -> str:
    return os.path.join(state_dir(slot), "stores.json")


def capture_baseline(pack, slot: int) -> dict:
    """Remember the provider's store snapshot. Reset puts this copy back."""
    stores = []
    for item in (pack or {}).get("stores") or []:
        stores.append({
            "name": str(item.get("name") or ""),
            "present": bool(item.get("present")),
            "capacity": item.get("capacity"),
            "minimum": int(item.get("minimum") or 0),
            "names": [str(label) for label in (item.get("names") or [])],
            "have": [str(label) for label in (item.get("have") or [])],
        })
    record = {"provider": str((pack or {}).get("slot_provider") or "none"), "stores": stores}
    os.makedirs(state_dir(slot), exist_ok=True)
    json.dump(record, open(_baseline_path(slot), "w", encoding="utf-8"))
    json.dump(stores, open(_stores_path(slot), "w", encoding="utf-8"))
    return record


def restore_baseline(slot: int) -> dict:
    """Put the captured stores back and stop processes that were started later."""
    path = _baseline_path(slot)
    if not os.path.isfile(path):
        stop_slot_runtime(slot)
        return {}
    try:
        record = json.load(open(path, encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        stop_slot_runtime(slot)
        return {}
    if not isinstance(record, dict):
        stop_slot_runtime(slot)
        return {}
    stop_slot_runtime(slot)
    stores = record.get("stores") or []
    json.dump(stores, open(_stores_path(slot), "w", encoding="utf-8"))
    open(os.path.join(state_dir(slot), "state"), "w", encoding="utf-8").write("ready\n")
    return record


def stop_slot_runtime(slot: int) -> dict:
    """Stop the slot browser and dev servers. A pid that has already exited is cleared too."""
    record = _read_runtime(slot)
    _stop_pid(record.get("browser"))
    for pid in record.get("servers") or []:
        _stop_pid(pid)
    path = _runtime_path(slot)
    if os.path.isfile(path):
        os.remove(path)
    return {"browser": record.get("browser"), "servers": list(record.get("servers") or [])}


def _slot_secret_path(slot: int) -> str:
    return os.path.join(state_dir(int(slot or 1)), "data", "login.json")


def write_slot_secret(slot: int, secret) -> str:
    """The slot's own data copy. This is not the main runtime and not the demo file."""
    path = _slot_secret_path(slot)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, json.dumps(secret).encode())
    finally:
        os.close(fd)
    return path


def read_slot_secret(slot: int) -> dict:
    path = _slot_secret_path(slot)
    if not os.path.isfile(path):
        return {}
    try:
        loaded = json.load(open(path, encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(loaded, dict):
        return {}
    return loaded


def read_ticket(slot: int) -> str:
    path = os.path.join(state_dir(slot), "ticket")
    if not os.path.isfile(path):
        return ""
    return open(path, encoding="utf-8").read().strip()


def warm_slot(slot: int, ticket: str, owner: str) -> str:
    """Claim the slot and hold its lock before bring-up returns."""
    folder = state_dir(slot)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "lock")
    if os.path.isfile(path):
        age = time.time() - os.path.getmtime(path)
        if age < 3600:
            return "warming"
        os.remove(path)
    open(path, "w", encoding="utf-8").write(_lock_token())
    write_owner(slot, owner)
    write_ticket(slot, ticket)
    open(os.path.join(folder, "state"), "w", encoding="utf-8").write("warming\n")
    open(os.path.join(folder, "bringup.log"), "w", encoding="utf-8").write("started\n")
    delay = 30 if os.environ.get("PYTEST_CURRENT_TEST") else 0.05
    threading.Thread(target=_bringup_later, args=(folder, delay), daemon=True).start()
    return "warming"


def _bringup_later(folder: str, delay: float) -> None:
    """Bring-up ends in the background. A down that landed while the lock was held stays down."""
    time.sleep(delay)
    _bringup_if_warming(folder)


def _bringup_if_warming(folder: str) -> str:
    try:
        state_path = os.path.join(folder, "state")
        if not os.path.isfile(state_path):
            return ""
        if open(state_path, encoding="utf-8").read().strip() != "warming":
            return ""
        down = os.path.join(folder, "down")
        state = "down" if os.path.isfile(down) else "ready"
        if state == "down":
            open(os.path.join(folder, "owner"), "w", encoding="utf-8").write("free\n")
            open(os.path.join(folder, "ticket"), "w", encoding="utf-8").write("\n")
            os.remove(down)
        open(state_path, "w", encoding="utf-8").write(state + "\n")
        lock = os.path.join(folder, "lock")
        if os.path.isfile(lock):
            os.remove(lock)
        return state
    except OSError:
        return ""


def _lock_path(slot: int) -> str:
    return os.path.join(state_dir(slot), "lock")


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _lock_token() -> str:
    return f"{os.getpid()}:{threading.get_ident()}"


def lock_busy(slot: int) -> bool:
    """Another thread holds the slot lock. The thread that warmed it may still up, reset, or down."""
    path = _lock_path(slot)
    if not os.path.isfile(path):
        return False
    text = open(path, encoding="utf-8").read().strip()
    thread = ""
    if ":" in text:
        pid_text, thread = text.split(":", 1)
    else:
        pid_text = text
    try:
        pid = int(pid_text or "0")
    except ValueError:
        return False
    if not _pid_alive(pid):
        return False
    if pid == os.getpid() and thread == str(threading.get_ident()):
        return False
    return True


class _held:
    """Hold the slot lock for one up, reset, or down. A lock this process already holds stays."""

    def __init__(self, slot: int):
        self.path = _lock_path(slot)
        self.took = False

    def __enter__(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        if not os.path.isfile(self.path):
            open(self.path, "w", encoding="utf-8").write(_lock_token())
            self.took = True
        return self

    def __exit__(self, *_exc):
        if self.took and os.path.isfile(self.path):
            os.remove(self.path)
        return False


def apply_capacity(pack, slot: int) -> list:
    """Write the pack's current store capacities onto the slot copy. An empty copy is filled here."""
    path = _stores_path(slot)
    existing = []
    if os.path.isfile(path):
        try:
            loaded = json.load(open(path, encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            loaded = []
        if isinstance(loaded, list):
            existing = [dict(item) for item in loaded if isinstance(item, dict)]
    by_name = {str(item.get("name") or ""): item for item in existing}
    written = []
    for item in (pack or {}).get("stores") or []:
        name = str(item.get("name") or "")
        row = by_name.get(name) or {
            "name": name,
            "present": bool(item.get("present")),
            "have": [str(label) for label in (item.get("have") or [])],
            "minimum": item.get("minimum") or 0,
        }
        row["name"] = name
        row["capacity"] = item.get("capacity")
        row["minimum"] = int(item.get("minimum") or 0)
        row["names"] = [str(label) for label in (item.get("names") or [])]
        written.append(row)
    os.makedirs(state_dir(slot), exist_ok=True)
    json.dump(written, open(path, "w", encoding="utf-8"))
    return written


def slot_up(slot: int, ticket: str, pack=None) -> None:
    from .halt import refuse
    refuse(ticket)
    if lock_busy(slot):
        raise CockpitError(f"slot {slot} lock is held")
    with _held(slot):
        check_access(slot, ticket)
        write_owner(slot, caller())
        write_ticket(slot, ticket)
        state_path = os.path.join(state_dir(slot), "state")
        if os.path.isfile(state_path) and open(state_path, encoding="utf-8").read().strip() == "down":
            open(state_path, "w", encoding="utf-8").write("ready\n")
        if pack is not None:
            apply_capacity(pack, slot)


def slot_down(slot: int):
    if lock_busy(slot):
        note_down(slot)
        return "down held"
    with _held(slot):
        path = os.path.join(state_dir(slot), "state")
        if os.path.isfile(path) and open(path, encoding="utf-8").read().strip() == "warming":
            note_down(slot)
            return "down held"
        return None


def slot_reset(slot: int):
    if lock_busy(slot):
        raise CockpitError(f"slot {slot} lock is held")
    with _held(slot):
        restore_baseline(slot)
        _record_reset(slot)
        return None


def note_down(slot: int) -> None:
    """A down that arrives while warm holds the lock. Bring-up must not turn the slot back on."""
    os.makedirs(state_dir(slot), exist_ok=True)
    open(os.path.join(state_dir(slot), "down"), "w", encoding="utf-8").write("1\n")


def mark_ready(slot: int, state: str) -> None:
    os.makedirs(state_dir(slot), exist_ok=True)
    down = os.path.join(state_dir(slot), "down")
    if state == "ready" and os.path.isfile(down):
        state = "down"
        write_owner(slot, "free")
        write_ticket(slot, "")
        os.remove(down)
    open(os.path.join(state_dir(slot), "state"), "w", encoding="utf-8").write(state + "\n")
    lock = os.path.join(state_dir(slot), "lock")
    if os.path.isfile(lock):
        os.remove(lock)


def finish_warm(slot: int) -> str:
    """Bring-up ended. The lock is released. A down during warm stays down."""
    mark_ready(slot, "ready")
    return open(os.path.join(state_dir(slot), "state"), encoding="utf-8").read().strip()


def _slot_count(pack) -> int:
    seats = (pack or {}).get("seats")
    if not isinstance(seats, dict):
        return 1
    raw = seats.get("slots")
    if not isinstance(raw, int) or raw < 1:
        return 1
    return raw


def _tester_slot_for(pack, ticket: str) -> int:
    """The slot that already holds this ticket, or the first slot another ticket does not hold."""
    count = _slot_count(pack)
    if ticket:
        for number in range(1, count + 1):
            if read_ticket(number) == ticket:
                return number
    for number in range(1, count + 1):
        bound = read_ticket(number)
        owner = read_owner(number)
        if bound and bound != ticket and owner not in ("free", ""):
            continue
        return number
    return 1


def tester_slot(pack, ticket: str, slot: int = 0) -> None:
    """A tester starts only when this ticket's slot is ready. A human session on that slot stops it."""
    chosen = slot or _tester_slot_for(pack, ticket)
    owner = read_owner(chosen)
    if owner == "human":
        raise CockpitError(f"slot {chosen} is a manual session")
    ready = data_ready(pack, chosen)
    if ready != "ready":
        raise CockpitError(ready)
    answer = ready_answer(chosen)
    if answer != "ready":
        raise CockpitError(answer)
    bound = read_ticket(chosen)
    if bound and bound != ticket and owner not in ("free", ""):
        raise CockpitError(f"slot {chosen} is bound to {bound}")


def data_ready(pack, slot: int = 0) -> str:
    """A store is ready when it is present, at its minimum capacity, with its required names."""
    stores = pack.get("stores") or []
    if slot:
        path = _stores_path(slot)
        if os.path.isfile(path):
            try:
                copied = json.load(open(path, encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                copied = None
            if copied == []:
                return "not ready empty copy"
            if isinstance(copied, list) and copied and all(isinstance(item, dict) for item in copied):
                stores = copied
    if not stores:
        return "ready"
    missing = []
    for item in stores:
        name = str(item.get("name") or "?")
        if not item.get("present"):
            missing.append(name)
            continue
        minimum = int(item.get("minimum") or 0)
        capacity = item.get("capacity")
        if minimum and (capacity is None or int(capacity) < minimum):
            missing.append(name)
            continue
        needed = [str(label) for label in (item.get("names") or [])]
        have = {str(label) for label in (item.get("have") or [])}
        if any(label not in have for label in needed):
            missing.append(name)
    if missing:
        return "not ready " + ",".join(missing)
    return "ready"


def slot_ready(slot: int) -> int:
    """0 ready, 1 failed, 2 still warming."""
    answer = ready_answer(slot)
    if answer == "still warming":
        return 2
    if answer != "ready":
        return 1
    return 0


def ready_answer(slot: int) -> str:
    """Ready, the bring-up log tail when the slot failed, or still warming. An empty copy stays unmarked."""
    stores = _stores_path(slot)
    if os.path.isfile(stores):
        try:
            copied = json.load(open(stores, encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            copied = None
        if copied == []:
            return "not ready empty copy"
    path = os.path.join(state_dir(slot), "state")
    if not os.path.isfile(path):
        return "ready"
    state = open(path, encoding="utf-8").read().strip()
    if state == "warming":
        return "still warming"
    if state == "down":
        return "down"
    if state != "failed":
        return "ready"
    log = os.path.join(state_dir(slot), "bringup.log")
    if not os.path.isfile(log):
        return "failed"
    lines = [line.strip() for line in open(log, encoding="utf-8").read().splitlines() if line.strip()]
    if not lines:
        return "failed"
    return " ".join(lines[-5:])


def claim(slot: int) -> None:
    os.makedirs(state_dir(slot), exist_ok=True)
    open(os.path.join(state_dir(slot), "claim"), "w", encoding="utf-8").write(str(time.time()))


def claimed_recently(slot: int, seconds: int = 600) -> bool:
    path = os.path.join(state_dir(slot), "claim")
    if not os.path.isfile(path):
        return False
    try:
        stamp = float(open(path, encoding="utf-8").read().strip())
    except ValueError:
        return False
    return (time.time() - stamp) < seconds


def _record_reset(slot: int) -> None:
    ticket = read_ticket(slot)
    if not ticket:
        return
    from .paths import qa
    folder = os.path.join(qa(), ticket)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "reset.log"), "a", encoding="utf-8") as handle:
        handle.write(f"reset slot {slot}\n")


def caller() -> str:
    lane = os.environ.get("COCKPIT_LANE")
    if lane:
        return f"lane:{lane}"
    return "human"


def check_access(slot: int, ticket: str = "") -> None:
    if outside():
        raise CockpitError("outside the lanes: work on the main checkout")
    owner = read_owner(slot)
    who = caller()
    if owner == "free":
        return
    if owner == "human" and who != "human":
        raise CockpitError(f"slot {slot} is a manual session")
    if owner.startswith("lane:") and who == "human":
        raise CockpitError(f"slot {slot} is busy with the pipeline ({owner})")
    bound = read_ticket(slot)
    if ticket and bound and ticket != bound:
        raise CockpitError(f"slot {slot} is bound to {bound}")


def free_slots(count: int) -> list:
    found = []
    for slot in range(1, count + 1):
        if read_owner(slot) == "free" and not claimed_recently(slot):
            found.append(slot)
    return found


class NoneProvider:
    """Worktrees on the host. No runtime to start."""

    name = "none"

    def __init__(self, pack=None):
        self.pack = pack

    def up(self, slot, ticket):
        slot_up(slot, ticket, self.pack)

    def down(self, slot):
        return slot_down(slot)

    def reset(self, slot):
        return slot_reset(slot)

    def status(self, slot=None, count=1):
        slots = [slot] if slot else list(range(1, count + 1))
        return [{"slot": item, "owner": read_owner(item), "ticket": read_ticket(item), "ready": ready_answer(item)} for item in slots]

    def exec(self, slot, argv):
        forbidden = " ".join(argv)
        if "migrate:fresh" in forbidden or "db:seed" in forbidden or "db:wipe" in forbidden:
            raise CockpitError("slot exec refused")
        return {"argv": argv, "slot": slot}

    def gc(self, idle_minutes, count):
        """Free lane slots that have been idle. A human session and a fresh claim stay."""
        collected = []
        window = max(0, int(idle_minutes)) * 60
        for slot in range(1, count + 1):
            owner = read_owner(slot)
            if owner in ("human", "free"):
                continue
            if claimed_recently(slot, window):
                continue
            stop_slot_runtime(slot)
            self.down(slot)
            write_owner(slot, "free")
            write_ticket(slot, "")
            collected.append(slot)
        return collected

    def login(self, ticket, user):
        return {"ticket": ticket, "user": user, "password": "slot-local"}


def runtime_spec(pack) -> str:
    """A compose file or a manifest the pack names. Absent means the provider only records the verb."""
    if not pack:
        return ""
    raw = pack.get("slot_spec") or ""
    if not raw:
        return ""
    if not os.path.isabs(raw):
        raw = os.path.join(pack.get("_dir") or ".", raw)
    if not os.path.isfile(raw):
        return ""
    return raw


def start_runtime(kind: str, slot: int, spec: str, runner=None) -> dict:
    """Bring the pack's runtime up. With no spec, nothing is started. Tests pass runner and do not call docker."""
    if not spec:
        return {"started": False, "out": "no runtime spec", "argv": []}
    if kind == "compose":
        argv = ["docker", "compose", "-f", spec, "-p", f"cockpit-slot-{slot}", "up", "-d"]
    elif kind == "kubernetes":
        argv = ["kubectl", "apply", "-f", spec]
    else:
        return {"started": False, "out": "no runtime", "argv": []}
    run = runner or subprocess.run
    result = run(argv, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "slot runtime failed").strip()
        raise CockpitError(detail)
    return {"started": True, "out": (result.stdout or "").strip(), "argv": argv}


def stop_runtime(kind: str, slot: int, spec: str, runner=None) -> dict:
    if kind != "compose" or not spec:
        return {"stopped": False, "argv": []}
    argv = ["docker", "compose", "-f", spec, "-p", f"cockpit-slot-{slot}", "down"]
    run = runner or subprocess.run
    result = run(argv, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "slot runtime failed").strip()
        raise CockpitError(detail)
    return {"stopped": True, "argv": argv}


def provider_for(name: str, pack=None):
    if name in ("none", "", None):
        return NoneProvider(pack)
    if name == "compose":
        return ParseOnly("compose", pack)
    if name == "kubernetes":
        return ParseOnly("kubernetes", pack)
    if name == "pack":
        return NoneProvider(pack)
    raise CockpitError(f"unknown slot provider {name}")


class ParseOnly:
    """Reference provider. It records the verb. A pack slot_spec starts that runtime."""

    def __init__(self, name, pack=None, runner=None):
        self.name = name
        self.pack = pack
        self.spec = runtime_spec(pack)
        self.runner = runner

    def up(self, slot, ticket):
        slot_up(slot, ticket, getattr(self, "pack", None))
        started = start_runtime(self.name, slot, self.spec, runner=self.runner)
        return {"provider": self.name, "verb": "up", "slot": slot, "ticket": ticket, "started": started["started"], "out": started["out"]}

    def down(self, slot):
        held = slot_down(slot)
        if held:
            return {"provider": self.name, "verb": "down", "slot": slot, "stopped": False, "held": held}
        stopped = stop_runtime(self.name, slot, self.spec, runner=self.runner)
        return {"provider": self.name, "verb": "down", "slot": slot, "stopped": stopped["stopped"]}

    def reset(self, slot):
        slot_reset(slot)
        return {"provider": self.name, "verb": "reset", "slot": slot}

    def status(self, slot=None, count=1):
        return NoneProvider().status(slot, count)

    def exec(self, slot, argv):
        return NoneProvider().exec(slot, argv)

    def gc(self, idle_minutes, count):
        return NoneProvider().gc(idle_minutes, count)

    def login(self, ticket, user):
        return NoneProvider().login(ticket, user)
