# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The card writes of a lane beside another pack. Its board's database is read-only to it: a card says which profile is
run, and a lane that wrote rows itself could name one that runs behind no barrier. What cockpit's own verbs write goes
over a socket of the pack's to this process, which takes the board from its own pack, never from the request, and gives
a card to a seat of that pack only.

The process also holds the board's database open, so that SQLite's side files are there for a reader that cannot make
them."""

import contextlib
import fcntl
import json
import os
import re
import socket
import socketserver
import sqlite3
import subprocess
import sys
import time
from typing import cast

from . import paths
from .docker_gate import SOCKET_LIMIT, answering
from .errors import CockpitError
from .store import read_db

ENV = "COCKPIT_BOARD_GATE"
INSIDE = "/run/cockpit/board.sock"  # where a lane finds its gate
MOST = 4 * 1024 * 1024  # a request's bytes
CREATE = frozenset(
    "op title body assignee created_by priority parents idempotency_key skills model_override reasoning_effort "
    "initial_status max_runtime_seconds block workspace_kind".split()
)
OPS = frozenset(
    "create comment block unblock schedule complete reclaim link assign edit archive promote specify".split()
)


def socket_path(pack: str) -> str:
    return os.path.join(paths.hermes_home(), "cockpit-barrier", pack, "board.sock")


def _own_seat(pack: str, name) -> bool:
    from .lanes import Lane, profile_dir

    name = str(name or "")
    return Lane.parse(name).pack == pack and os.path.basename(name) == name and os.path.isdir(profile_dir(name))


# What may be done to a card nobody holds: none of these changes what would run, or who runs it is checked
ON_A_FREE_CARD = frozenset({"comment", "assign", "archive", "link", "create", "attach", "attach_url"})
# A path a card's summary or result names is uploaded to the person's chat by Hermes, with no barrier around it
_PATH = re.compile(r"(?<![/:\w.])(?:~/|/|[A-Za-z]:[/\\])(?:[\w.\-]+[/\\])*[\w.\-]+\.\w+\b")


def unsent(text):
    """The text with every path it names written so that nothing takes it for a file to upload."""
    while isinstance(text, str) and _PATH.search(text):
        text = _PATH.sub(lambda found: found.group(0).replace("/", "\u2215").replace("\\", "\u29f5"), text)
    return text


def held_elsewhere(pack: str, board: str, kind: str, cards) -> str:
    """Why a card among `cards` is not this pack's to change: a profile of another pack, or one behind no barrier, holds
    it and would run what was written there. "" when none is."""
    from .kanban import db_path

    database = db_path(board)
    named = [str(card) for card in cards if card]
    if not named or not os.path.isfile(database):
        return ""
    with contextlib.closing(read_db(database)) as connection:
        for card in named:
            row = connection.execute("select assignee from main.tasks where id = ?", (card,)).fetchone()
            if row is None or (not row[0] and kind in ON_A_FREE_CARD) or (row[0] and _own_seat(pack, row[0])):
                continue
            return f"the card {card} is held by {row[0] or 'nobody'}: a lane changes only its pack's seats' cards"
    return ""


def _keyed(board: str, op: dict) -> list:
    """The cards already there under a create's key: Hermes answers with that card, for the ops after it to change."""
    from .kanban import db_path

    database, key = db_path(board), str(op.get("idempotency_key") or "")
    if op.get("op") != "create" or not key or not os.path.isfile(database):
        return []
    with contextlib.closing(read_db(database)) as connection:
        rows = connection.execute("select id from main.tasks where idempotency_key = ?", (key,)).fetchall()
    return [row[0] for row in rows]


def _named_cards(op: dict) -> list:
    parents = op.get("parents") or []
    return [op.get("id"), op.get("parent"), op.get("child"), *([parents] if isinstance(parents, str) else parents)]


def refusal(pack: str, op: dict) -> str:
    """Why one write is not passed on; "" when it is."""
    kind = op.get("op")
    if kind not in OPS:
        return f"the board write {kind!r} is not a lane's to make"
    if kind == "create":
        extra = sorted(set(op) - CREATE)
        if extra or op.get("workspace_kind") not in (None, "scratch"):
            return f"a lane's card starts in a scratch folder of its own: {', '.join(extra) or 'workspace_kind'}"
        if not _own_seat(pack, op.get("assignee")):
            return f"a card is given to a seat of its own pack: {op.get('assignee')!r} is none of {pack}"
    if kind == "assign" and not _own_seat(pack, op.get("profile")):
        return f"a card is given to a seat of its own pack: {op.get('profile')!r} is none of {pack}"
    return ""


def write(pack: str, board: str, request: dict) -> dict:
    """The request's writes on the pack's own board, all of them or none."""
    from .hermes_runtime import run_here

    ops = request.get("ops")
    if not isinstance(ops, list) or not all(isinstance(op, dict) for op in ops):
        raise CockpitError("the request is not a list of board writes")
    if request.get("board") != board:
        raise CockpitError(f"the board of pack {pack} is {board}: no other is written")
    wrong = [refusal(pack, op) for op in ops]
    wrong += [held_elsewhere(pack, board, str(op.get("op")), _named_cards(op)) for op in ops]
    wrong += [held_elsewhere(pack, board, "edit", _keyed(board, op)) for op in ops]  # as a change of that card
    if any(wrong):
        raise CockpitError("; ".join(said for said in wrong if said))
    ops = [{key: unsent(value) if key in ("summary", "result") else value for key, value in op.items()} for op in ops]
    return run_here("board", {"board": board, "ops": ops})


def ask(request: dict) -> dict:
    """A lane's side of `write`."""
    with socket.socket(socket.AF_UNIX) as line:
        line.settimeout(180)
        try:
            line.connect(os.environ[ENV])
            line.sendall(json.dumps(request).encode())
            line.shutdown(socket.SHUT_WR)
            said = json.loads(b"".join(iter(lambda: line.recv(65536), b"")))
        except (OSError, ValueError) as exc:
            raise CockpitError(f"hermes board helper failed: the board gate does not answer ({exc})") from exc
    if "error" in said:
        raise CockpitError(f"hermes board helper failed: {said['error']}")
    return said["answer"]


class Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        try:
            body = self.rfile.read(MOST + 1)
            if len(body) > MOST:
                raise CockpitError("the request is too large")
            gate = cast("Gate", self.server)
            said: dict = {"answer": write(gate.pack, gate.board, json.loads(body))}
        except Exception as exc:  # noqa: BLE001 - whatever is wrong is the caller's answer, never a gate that ends
            said = {"error": str(exc)[-600:]}
        try:
            self.wfile.write(json.dumps(said).encode())
        except OSError:
            pass  # the lane's side is gone: there is nobody to tell


class Gate(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def __init__(self, path: str, pack: str) -> None:
        from .kanban import db_path
        from .pack import load

        with paths.use_pack(pack):
            self.board = load(paths.pack_path())["board"]
        self.pack, self.database = pack, db_path(self.board)
        self.held: sqlite3.Connection | None = None
        self._code = os.stat(__file__).st_mtime_ns
        if os.path.exists(path):
            os.remove(path)
        super().__init__(path, Handler)
        os.chmod(path, 0o600)
        self.hold()

    def hold(self) -> None:
        if self.held is None and os.path.isfile(self.database):
            held = self.held = read_db(self.database, shared=True)
            held.execute("select count(*) from sqlite_master").fetchone()

    def service_actions(self) -> None:
        """An updated cockpit ends the gate of the old one, and a gate whose socket is gone ends itself."""
        try:
            self.hold()
            stale = os.stat(__file__).st_mtime_ns != self._code or not os.path.exists(str(self.server_address))
        except (OSError, sqlite3.Error):
            stale = True
        if stale:
            self._BaseServer__shutdown_request = True


def serve(pack: str) -> None:
    """Run the pack's gate until the program changes. A second one of the same pack ends at once."""
    path = socket_path(pack)
    if len(path.encode()) > SOCKET_LIMIT:
        raise CockpitError(f"the board gate's address is too long for a socket: {path}")
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    with open(path + ".lock", "w", encoding="utf-8") as lock:  # the kernel frees it when the process ends
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return
        with Gate(path, pack) as gate:
            gate.serve_forever()


def ensure(pack: str, wait: float = 5.0) -> str:
    """Start the pack's gate when its barrier is on and none answers. What was done."""
    if not paths.barred(pack):
        return "none needed"
    path = socket_path(pack)
    if answering(path):
        return "running"
    program = os.path.join(paths.PLUGIN_ROOT, "hooks", "board_gate.py")
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    with open(path + ".log", "ab") as log:
        subprocess.Popen([sys.executable, program, pack], stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                         start_new_session=True, env={**os.environ, paths.PACK_ENV: pack})  # fmt: skip
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if answering(path):
            return "started"
        time.sleep(0.05)
    raise CockpitError(f"the board gate of pack {pack} did not start: {path}.log")
