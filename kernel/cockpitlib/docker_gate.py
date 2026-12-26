# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Docker socket a lane gets once several packs are bound. The real one gives every folder on the machine, so the
barrier hides it and puts this one in its place: list, inspect, logs, start, stop and exec, only on containers that
carry a label of the lane's pack. It builds what it passes on itself, and everything else is refused. One process a
pack; housekeeping starts it again. With the gate down a Docker command fails; it never reaches the real socket."""

import fcntl
import fnmatch
import http.client
import json
import os
import re
import select
import socket
import socketserver
import subprocess
import sys
import time

from . import paths
from .errors import CockpitError
from .store import write_text

UPSTREAM = "/var/run/docker.sock"
INSIDE = "/run/docker.sock"  # where a lane finds its gate
VERSION = re.compile(r"/(?:v\d+\.\d+/)?")
ONE = re.compile(
    r"containers/([A-Za-z0-9][A-Za-z0-9_.-]*)/(json|logs|top|stats|start|stop|restart|kill|wait|resize|exec)"
)
EXEC = re.compile(r"exec/([a-f0-9]+)/(start|json|resize)")
READS = ("json", "logs", "top", "stats")
# The keys of an exec that are passed on; Privileged is set to false whatever was asked.
EXEC_KEYS = (
    "AttachStdin",
    "AttachStdout",
    "AttachStderr",
    "DetachKeys",
    "Tty",
    "Env",
    "Cmd",
    "User",
    "WorkingDir",
    "ConsoleSize",
)
START_KEYS = ("Detach", "Tty", "ConsoleSize")
BODY_LIMIT = 1024 * 1024
SOCKET_LIMIT = 100  # a unix socket's address holds about 108 bytes


def _record() -> str:
    return os.path.join(paths.hermes_home(), "cockpit-barrier", "docker-upstream")


def upstream() -> str:
    """The person's own Docker socket: this process's DOCKER_HOST, else the one their setup saw (a cron job has no
    shell's variables), else the usual one."""
    host = os.environ.get("DOCKER_HOST") or ""
    if host.startswith("unix://") and host != "unix://" + INSIDE:
        return host.removeprefix("unix://")
    try:
        with open(_record(), encoding="utf-8") as handle:
            return handle.read().strip() or UPSTREAM
    except OSError:
        return UPSTREAM


def record_upstream() -> None:
    """Keep the socket this shell names, for the processes that are started without it."""
    host = os.environ.get("DOCKER_HOST") or ""
    if host.startswith("unix://") and host != "unix://" + INSIDE:
        write_text(_record(), host.removeprefix("unix://") + "\n")


def socket_path(pack: str) -> str:
    return os.path.join(paths.hermes_home(), "cockpit-barrier", pack, "docker.sock")


def rules(pack: str) -> list:
    """The labels, as `key=value` with shell wildcards in the value, that make a container this pack's."""
    from . import barrier_pins
    from .barrier import every_pack

    table = every_pack()  # as the person's setup last read them: an edit of the pack file waits for the next
    found = barrier_pins.pinned(pack, table[pack], table).get("containers")
    return list(found) if found else [f"cockpit.pack={pack}"]


def owned(labels, wanted: list) -> bool:
    labels = labels if isinstance(labels, dict) else {}
    for rule in wanted:
        key, _equals, pattern = rule.partition("=")
        if key in labels and fnmatch.fnmatchcase(str(labels[key]), pattern):
            return True
    return False


def _kept(body: bytes, keys: tuple) -> dict:
    """The named keys of a request's body and no other. Docker reads a key whatever its case."""
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise CockpitError("the request's body is not a mapping")
    named = {key.lower(): key for key in keys}
    return {named[key.lower()]: value for key, value in data.items() if key.lower() in named}


class _Socket(http.client.HTTPConnection):
    def __init__(self, path: str) -> None:
        super().__init__("docker", timeout=600)
        self.path = path

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.connect(self.path)


class Handler(socketserver.StreamRequestHandler):
    rbufsize = 0  # what follows a request is a command's input, read from the socket itself
    server: "Gate"

    def handle(self) -> None:
        try:
            self._serve()
        except (CockpitError, OSError, http.client.HTTPException, ValueError) as exc:
            self._answer(403 if isinstance(exc, CockpitError) else 502, {"message": str(exc)})

    def _request(self) -> tuple:
        method, target = self.rfile.readline(8192).decode("latin-1").split()[:2]
        headers = {}
        for _ in range(100):
            line = self.rfile.readline(8192).decode("latin-1").strip()
            if not line:
                break
            name, _colon, value = line.partition(":")
            headers[name.lower()] = value
        if "transfer-encoding" in headers:  # said after the whole head is read, so the answer reaches the lane
            raise CockpitError("a chunked request is not passed on")
        length = int(headers.get("content-length") or 0)
        if not 0 <= length <= BODY_LIMIT:
            raise CockpitError("the request's body is too long")
        body = b""
        while len(body) < length:
            part = self.rfile.read(length - len(body))
            if not part:
                break
            body += part
        return method, target, body

    def _serve(self) -> None:
        method, target, body = self._request()
        path, _mark, query = target.partition("?")
        start = VERSION.match(path)
        rest = path[start.end() :] if start else ""
        if not start or not rest or "%" in path or ".." in path:
            raise CockpitError("the request's path is not one the gate reads")
        prefix, query = path[: start.end()], f"?{query}" if query else ""
        if method in ("GET", "HEAD") and rest in ("_ping", "version"):
            return self._stream(method, target)
        if method == "GET" and rest == "containers/json":
            return self._list(target)
        one, run = ONE.fullmatch(rest), EXEC.fullmatch(rest)
        if one and method == ("GET" if one[2] in READS else "POST"):
            return self._container(prefix, one[1], one[2], query, body)
        if run and method == ("GET" if run[2] == "json" else "POST"):
            return self._exec(target, run[1], run[2], body)
        raise CockpitError(
            f"cockpit's Docker gate does not pass on {method} {rest}: it lists, reads, starts, stops and "
            "execs in the containers of this pack"
        )

    def _ask(self, method: str, target: str, body: bytes = b"") -> tuple:
        connection = _Socket(self.server.upstream)
        try:
            connection.request(
                method, target, body=body, headers={"Content-Type": "application/json", "Host": "docker"}
            )
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def _answer(self, status: int, data) -> None:
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        head = f"HTTP/1.1 {status} {http.client.responses.get(status, '')}\r\nContent-Type: application/json\r\n"
        head += f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n"
        try:
            self.connection.sendall(head.encode("latin-1") + body)
        except OSError:
            pass  # the lane's side is gone: there is nobody to tell

    def _list(self, target: str) -> None:
        status, data = self._ask("GET", target)
        if status != 200:
            return self._answer(status, data)
        wanted = self.server.rules()
        return self._answer(200, [row for row in json.loads(data) if owned(row.get("Labels"), wanted)])

    def _container(self, prefix: str, name: str, verb: str, query: str, body: bytes) -> None:
        status, data = self._ask("GET", f"{prefix}containers/{name}/json")
        found = json.loads(data) if status == 200 else {}
        if not owned((found.get("Config") or {}).get("Labels"), self.server.rules()):
            return self._answer(404, {"message": f"No such container: {name}"})
        target = f"{prefix}containers/{found['Id']}/{verb}{query}"  # by its id: a name can be given to another
        if verb == "exec":
            asked = {**_kept(body, EXEC_KEYS), "Privileged": False}
            status, data = self._ask("POST", target, json.dumps(asked).encode())
            if status == 201:
                self.server.execs.add(json.loads(data)["Id"])
            return self._answer(status, data)
        return self._stream("GET" if verb in READS else "POST", target)

    def _exec(self, target: str, ident: str, verb: str, body: bytes) -> None:
        if ident not in self.server.execs:
            return self._answer(404, {"message": f"No such exec instance: {ident}"})
        if verb != "start":
            return self._stream("GET" if verb == "json" else "POST", target)
        asked = _kept(body, START_KEYS)
        if asked.get("Detach"):
            status, data = self._ask("POST", target, json.dumps(asked).encode())
            return self._answer(status, data)
        return self._stream("POST", target, json.dumps(asked).encode(), attached=True)

    def _stream(self, method: str, target: str, body: bytes = b"", attached: bool = False) -> None:
        """Pass one request on and its answer back as it comes. What the lane sends after it is passed on only as the
        input of an exec that Docker has taken the connection over for, never read as a further request."""
        connection = "Upgrade\r\nUpgrade: tcp" if attached else "close"
        head = f"{method} {target} HTTP/1.1\r\nHost: docker\r\nContent-Type: application/json\r\n"
        head += f"Content-Length: {len(body)}\r\nConnection: {connection}\r\n\r\n"
        with socket.socket(socket.AF_UNIX) as up:
            up.connect(self.server.upstream)
            up.sendall(head.encode("latin-1") + body)
            first = b""
            while b"\r\n\r\n" not in first:
                part = up.recv(65536)
                if not part:
                    break
                first += part
            self.connection.sendall(first)
            answer = first.split(b"\r\n\r\n")[0].lower()
            taken = attached and (b" 101 " in answer.split(b"\r\n")[0] or b"application/vnd.docker." in answer)
            if attached and not taken:
                up.shutdown(socket.SHUT_WR)
            _pipe(self.connection, up, taken)


def _pipe(client, up, forward: bool) -> None:
    """Docker's side to the lane until it ends; the lane's to Docker when `forward`, else only watched for its end."""
    watched = [client, up]
    while True:
        ready = select.select(watched, [], [])[0]
        if up in ready:
            data = up.recv(65536)
            if not data:
                return
            client.sendall(data)
        if client in ready:
            data = client.recv(65536)
            if data and forward:
                up.sendall(data)
            elif not data:
                if not forward:
                    return
                up.shutdown(socket.SHUT_WR)  # the input ended; the output goes on
                watched = [up]


class Gate(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def __init__(self, path: str, pack: str, real: str) -> None:
        self.upstream, self.pack = real, pack
        self.execs: set = set()  # the execs made through this gate: no other is started
        self._code = os.stat(__file__).st_mtime_ns
        if os.path.exists(path):
            os.remove(path)
        super().__init__(path, Handler)
        os.chmod(path, 0o600)

    def rules(self) -> list:
        return rules(self.pack)

    def service_actions(self) -> None:
        """An updated cockpit ends the gate of the old one, and a gate whose socket is gone ends itself."""
        try:
            stale = os.stat(__file__).st_mtime_ns != self._code or not os.path.exists(str(self.server_address))
        except OSError:
            stale = True
        if stale:
            self._BaseServer__shutdown_request = True


def serve(pack: str) -> None:
    """Run the pack's gate until the program changes. A second one of the same pack ends at once."""
    path = socket_path(pack)
    if len(path.encode()) > SOCKET_LIMIT:
        raise CockpitError(f"the Docker gate's address is too long for a socket: {path}")
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    with open(path + ".lock", "w", encoding="utf-8") as lock:  # the kernel frees it when the process ends
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return
        with Gate(path, pack, upstream()) as gate:
            gate.serve_forever()


def answering(path: str) -> bool:
    with socket.socket(socket.AF_UNIX) as probe:
        try:
            probe.connect(path)
        except OSError:
            return False
    return True


def ensure(pack: str, wait: float = 5.0) -> str:
    """Start the pack's gate when its barrier is on, this machine has Docker and none answers. What was done."""
    if not paths.barred(pack) or not os.path.exists(upstream()):
        return "none needed"
    path = socket_path(pack)
    if answering(path):
        return "running"
    program = os.path.join(paths.PLUGIN_ROOT, "hooks", "docker_gate.py")
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    with open(path + ".log", "ab") as log:
        subprocess.Popen([sys.executable, program, pack], stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                         start_new_session=True, env={**os.environ, paths.PACK_ENV: pack})  # fmt: skip
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if answering(path):
            return "started"
        time.sleep(0.05)
    raise CockpitError(f"the Docker gate of pack {pack} did not start: {path}.log")
