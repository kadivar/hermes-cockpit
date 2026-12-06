# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The pack key `agent_credentials`: credentials of the agents' own, kept outside every file, that cockpit's calls and its
seats use in place of the human's logins. A pack without the key behaves as before: each function here then changes
nothing and starts nothing.

The rule: a credential's value never enters this process for the forge or for git. `forge_command` is put in front of
each forge command and places the token in that command's own environment; `git_config` names the credential helper git
asks by itself. The one value cockpit reads is the key its vault is sealed with (`vault_key`), on a pipe, and no lane
may run the program that gives it.

`status` exits 3 while the credentials are locked. Locked is one Inbox row with Unlock, no automatic publish and no row
for a watcher that failed only for that; the pack's commands say so with the word `secrets_locked`.
"""

import os
import re
import shutil
import subprocess

from .errors import CockpitError, PackError

KEY = "agent_credentials"
COMMANDS = ("forge_command", "status", "unlock", "vault_key")
FIELDS = (*COMMANDS, "git_config")
LOCKED_EXIT = 3
MARKER = "secrets_locked"  # what the pack's commands print when locked, and the id of the Inbox row
ACT = "unlock-credentials"
STATUS_SECONDS = 20
UNLOCK_SECONDS = 25  # the Desktop gives a request thirty: an unlock that waits for a person detaches itself
KEY_SECONDS = 30
MIN_KEY = 16
GIT_NAME = re.compile(r"[A-Za-z][A-Za-z0-9-]*\.(?:.*\.)?[A-Za-z][A-Za-z0-9-]*")
# settings that would reopen or redirect a push, or run something else in git's place
REFUSED_GIT = re.compile(
    r"^(?:remote|alias|include|includeif)\.|pushurl|pushinsteadof|hookspath|sshcommand", re.IGNORECASE
)


def settings(pack=None) -> dict:
    """The block of the pack given, else of the bound pack; empty when there is none."""
    if pack is None:
        from .vault import _bound_pack

        pack = _bound_pack()
    return (pack or {}).get(KEY) or {}


# --- the forge and git ----------------------------------------------------------------------------------------------


def forge_argv(argv, pack=None) -> list:
    """A forge command with the pack's wrapper in front of it."""
    return [*(settings(pack).get("forge_command") or []), *argv]


def git_env_values(pairs, environ) -> dict:
    """git's settings-by-environment for these pairs, after any the environment already carries: git reads them in
    order, so the pack's come last."""
    carried = str(environ.get("GIT_CONFIG_COUNT") or "")
    start = int(carried) if carried.isdigit() else 0
    values = {}
    for index, (name, value) in enumerate(pairs, start):
        values[f"GIT_CONFIG_KEY_{index}"] = name
        values[f"GIT_CONFIG_VALUE_{index}"] = value
    return {"GIT_CONFIG_COUNT": str(start + len(pairs)), **values} if pairs else {}


def seat_git_values(pack) -> dict:
    """What a seat's .env carries of git_config."""
    return git_env_values(((pack or {}).get(KEY) or {}).get("git_config") or [], {})


def git_env(pack=None):
    """The environment of a git command that reaches a remote or makes a commit, or None for this process's own."""
    pairs = settings(pack).get("git_config")
    return {**os.environ, **git_env_values(pairs, os.environ)} if pairs else None


# --- locked, unlock, the vault's key --------------------------------------------------------------------------------


def _command(argv, seconds, env=None):
    """The finished command, or None when it could not start or ran out of time."""
    try:
        return subprocess.run(
            argv, capture_output=True, check=False, timeout=seconds, stdin=subprocess.DEVNULL, env=env
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def status_code(pack):
    """The status command's exit code; None when the pack names none, -1 when it did not answer."""
    argv = settings(pack).get("status")
    if not argv:
        return None
    done = _command(argv, STATUS_SECONDS)
    return -1 if done is None else done.returncode


def locked(pack=None) -> bool:
    return status_code(pack) == LOCKED_EXIT


def unlock(pack=None) -> str:
    """The human's unlock. The pack's command starts it and returns; it runs outside a lane's environment."""
    argv = settings(pack).get("unlock")
    if not argv:
        raise CockpitError("the pack names no unlock command (agent_credentials.unlock)")
    env = {name: value for name, value in os.environ.items() if name != "COCKPIT_LANE"}
    done = _command(argv, UNLOCK_SECONDS, env)
    if done is None:
        raise CockpitError(
            f"the unlock command ({argv[0]}) did not start, or did not return in {UNLOCK_SECONDS} s: "
            "it starts the unlock and returns"
        )
    said = (done.stdout if done.returncode == 0 else done.stderr or done.stdout).decode("utf-8", "replace")
    last = ([line.strip() for line in said.splitlines() if line.strip()] or [""])[-1][-300:]
    if done.returncode != 0:
        raise CockpitError(f"unlock: {last or f'exit {done.returncode}'}")
    return last or "unlock started"


def vault_key(pack=None) -> bytes:
    """The key the vault is sealed with. Its output is never put in a message."""
    from .vault_key import VaultLocked

    argv = settings(pack).get("vault_key")
    if not argv:
        raise VaultLocked(
            "this vault is sealed with a key and the pack names no agent_credentials.vault_key", "elsewhere"
        )
    done = _command(argv, KEY_SECONDS)
    if done is None:
        raise CockpitError(f"agent_credentials.vault_key ({argv[0]}) did not start or did not answer")
    if done.returncode == LOCKED_EXIT:
        raise VaultLocked(f"the agent credentials are locked: unlock them, then try again ({MARKER})", "locked")
    if done.returncode != 0:
        raise CockpitError(f"agent_credentials.vault_key ({argv[0]}): exit {done.returncode}")
    key = done.stdout.strip()
    if len(key) < MIN_KEY:
        raise CockpitError("agent_credentials.vault_key gave no key")
    return key


def denies(pack) -> list:
    """What no lane and no editor session outside the lanes may name: the program that gives the vault's key."""
    argv = settings(pack or {}).get("vault_key")
    return [rf"(?<![\w.-]){re.escape(os.path.basename(argv[0]))}(?![\w.-])"] if argv else []


# --- the Inbox, the watchers, doctor --------------------------------------------------------------------------------


def inbox_row(pack) -> dict:
    actions = []
    if settings(pack).get("unlock"):
        actions.append(
            {"label": "Unlock", "act": {"do": ACT}, "hint": "runs the pack's unlock as you; it may ask you to approve"}
        )
    return {
        "id": MARKER,
        "tone": "warn",
        "what": "The agent credentials are locked: lanes and watchers wait until you unlock them",
        "detail": {
            "title": "Unlock the agent credentials",
            "fields": [
                {
                    "label": "what waits",
                    "text": "Forge calls, automatic publishing and the vault. Nothing retries around it.",
                },
                {"label": "recommended", "text": "Unlock. This row goes once the credentials are usable again."},
            ],
            "actions": actions,
        },
    }


def steps(pack) -> tuple:
    """Housekeeping's own step for a pack that says when it is locked; none for one that does not."""
    return (("agent-credentials", step),) if settings(pack).get("status") else ()


def step(pack) -> str:
    """One Inbox row while locked, none otherwise. A row already there keeps what a press said on it."""
    from .own_rows import ids, raise_row

    if not locked(pack):
        settle(pack)
        return "unlocked"
    if MARKER not in ids(MARKER):
        raise_row(inbox_row(pack))
    return "locked"


def settle(pack) -> None:
    """Take the row away once the credentials are no longer locked; asks nothing while there is no row."""
    from .own_rows import clear, ids

    if MARKER in ids(MARKER) and not locked(pack):
        clear(MARKER)


def fold(pack, rows: list) -> list:
    """A watcher that failed only because the credentials are locked is not a row of its own: the locked row says it."""
    if not settings(pack).get("status"):
        return rows
    return [
        row for row in rows if MARKER not in f"{row['record'].get('output') or ''} {row['record'].get('summary') or ''}"
    ]


def auto_rules(pack) -> list:
    """outbox.auto, empty while locked: a publish would only fail."""
    rules = (((pack or {}).get("outbox") or {}).get("auto")) or []
    return [] if rules and locked(pack) else rules


# --- the pack -------------------------------------------------------------------------------------------------------


def _argv(raw, folder: str, name: str) -> list:
    """The command's words: {pack} filled, and a first word with a / that is not absolute read from the pack folder, as
    in the pack's other commands."""
    if not isinstance(raw, list) or not raw or not all(isinstance(word, str) and word for word in raw):
        raise PackError(f"agent_credentials.{name} is a command: a list of words")
    words = [word.replace("{pack}", folder) for word in raw]
    if os.sep in words[0] and not os.path.isabs(words[0]):
        words[0] = os.path.join(folder, words[0])
    return words


def unusable(pack) -> list:
    """One line for each reason the block cannot work on this machine: a command whose program cannot be run, or a git
    too old to take its settings from the environment (it would use the human's own, saying nothing)."""
    block = settings(pack)
    lines = [
        f"agent_credentials.{name}: {block[name][0]} is not a program that can be run"
        for name in COMMANDS
        if name in block and not shutil.which(block[name][0])
    ]
    if block.get("git_config") and (old := _old_git()):
        lines.append(f"agent_credentials.git_config needs git 2.31 or newer, and this is {old}: it ignores them")
    return lines


def _old_git() -> str:
    """What `git --version` says when it is older than GIT_CONFIG_COUNT (2.31), else ''."""
    done = _command(["git", "--version"], STATUS_SECONDS)
    said = done.stdout.decode("utf-8", "replace").strip() if done else ""
    found = re.search(r"(\d+)\.(\d+)", said)
    return said if found and (int(found[1]), int(found[2])) < (2, 31) else ""


def _pairs(raw, folder: str) -> list:
    shape = "agent_credentials.git_config is a list of [name, value] git settings"
    if not isinstance(raw, list) or not all(
        isinstance(pair, list) and len(pair) == 2 and all(isinstance(word, str) for word in pair) for pair in raw
    ):
        raise PackError(shape)
    pairs = []
    for name, value in raw:
        filled = value.replace("{pack}", folder)
        if not GIT_NAME.fullmatch(name):
            raise PackError(f"{shape}: {name!r} is no setting name")
        if REFUSED_GIT.search(name):
            raise PackError(f"agent_credentials.git_config cannot set {name}: the lanes' push fence stays")
        if any(mark in name + filled for mark in "\n\r#'\""):
            raise PackError(
                f"agent_credentials.git_config {name}: one line without quotes or # (a seat's .env holds it)"
            )
        pairs.append([name, filled])
    return pairs


def _seat_names(data) -> list:
    config = data.get("seat_config") or {}
    return [
        name
        for block in config.values()
        if isinstance(block, dict)
        for name in (block.get("env") or {})
        if str(name).startswith("GIT_CONFIG_")
    ]


def check(data) -> None:
    """The pack's block, with `{pack}` filled in its commands and values."""
    raw = data.get(KEY)
    if raw is None:
        return
    if not isinstance(raw, dict) or not raw or set(raw) - set(FIELDS):
        raise PackError(f"agent_credentials takes {', '.join(FIELDS)}")
    block = {name: _argv(raw[name], data["_dir"], name) for name in COMMANDS if name in raw}
    if "vault_key" in block and not os.path.isabs(block["vault_key"][0]):
        raise PackError("agent_credentials.vault_key starts with the path of a program of its own, not a name on PATH")
    if "git_config" in raw:
        block["git_config"] = _pairs(raw["git_config"], data["_dir"])
        if _seat_names(data):
            raise PackError(f"seat_config env cannot set {_seat_names(data)[0]} beside agent_credentials.git_config")
    data[KEY] = block
