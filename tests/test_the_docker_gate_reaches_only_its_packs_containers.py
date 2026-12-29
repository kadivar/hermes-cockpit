# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The socket a lane has in Docker's place, run against a stand-in daemon: what it passes on, what it refuses, and that
nothing a lane sends after a request reaches Docker as a request of its own."""

import contextlib
import errno
import json
import shutil
import socket
import socketserver
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler

import pytest

from cockpitlib import barrier, docker_gate, paths
from cockpitlib.errors import CockpitError
from cockpitlib.pack import load
from tests.support.two_packs import bar

CONTAINERS = {"aaa1": ("mine", {"cockpit.pack": "acme"}), "bbb2": ("theirs", {"cockpit.pack": "bravo"})}


class Daemon(BaseHTTPRequestHandler):
    """Answers what the tests ask and keeps what reached it."""

    protocol_version = "HTTP/1.1"
    seen: list = []

    def log_message(self, *args) -> None:
        pass

    def _say(self, status: int, data) -> None:
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def _found(self, name: str):
        return next(((i, n, labels) for i, (n, labels) in CONTAINERS.items() if name in (i, n)), None)

    def do_GET(self) -> None:  # noqa: N802 - the server's name for it
        Daemon.seen.append(("GET", self.path, b""))
        parts = (
            self.path.split("?")[0].strip("/").split("/")[1:] if self.path.startswith("/v") else [self.path.strip("/")]
        )
        if parts == ["containers", "json"]:
            return self._say(200, [{"Id": i, "Names": [n], "Labels": labels} for i, (n, labels) in CONTAINERS.items()])
        if parts[0] == "containers" and self._found(parts[1]):
            ident, _name, labels = self._found(parts[1])
            return self._say(200, {"Id": ident, "Config": {"Labels": labels}})
        return self._say(200 if parts[0] in ("_ping", "version", "exec") else 404, {})

    def do_POST(self) -> None:  # noqa: N802
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        Daemon.seen.append(("POST", self.path, body))
        if self.path.endswith("/exec"):
            return self._say(201, {"Id": "e1f2"})
        if self.path.endswith("/exec/e1f2/start") and self.headers.get("Upgrade"):
            self.wfile.write(b"HTTP/1.1 101 UPGRADED\r\nConnection: Upgrade\r\nUpgrade: tcp\r\n\r\n")
            while line := self.rfile.readline():
                self.wfile.write(b"got " + line)
            self.close_connection = True
            return None
        return self._say(204, {})


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def get_request(self):
        connection, _address = super().get_request()
        return connection, ("", 0)


def _no_more_to_send(lane: socket.socket) -> None:
    """The gate may have answered and hung up already. Linux lets the lane end its side then, macOS says it is not
    connected; the answer can be read either way."""
    try:
        lane.shutdown(socket.SHUT_WR)
    except OSError as exc:
        if exc.errno != errno.ENOTCONN:
            raise


@pytest.fixture
def gate(two_packs):
    folder = tempfile.mkdtemp(prefix="gate-", dir="/tmp")  # noqa: S108 - a socket's address is short
    Daemon.seen = []
    running = []
    for server in (Server(f"{folder}/real", Daemon), None):
        server = server or docker_gate.Gate(f"{folder}/gate", "acme", f"{folder}/real")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        running.append(server)

    def ask(method: str, path: str, body=None, more: bytes = b"", raw: bytes = b"") -> tuple:
        data = b"" if body is None else json.dumps(body).encode()
        with socket.socket(socket.AF_UNIX) as lane:
            lane.connect(f"{folder}/gate")
            head = f"{method} {path} HTTP/1.1\r\nContent-Length: {len(data)}\r\n\r\n".encode()
            lane.sendall(raw or head + data + more)
            if not more:
                _no_more_to_send(lane)
            said = b""
            while part := lane.recv(65536):
                said += part
                if more and b"got " in said:
                    _no_more_to_send(lane)
        head, _gap, answer = said.partition(b"\r\n\r\n")
        return int(head.split()[1]), answer

    yield ask
    for server in running:
        server.shutdown()
        server.server_close()
    shutil.rmtree(folder)


def _reached(verb: str) -> list:
    return [path for method, path, _body in Daemon.seen if method == "POST" and path.endswith(verb)]


def test_it_lists_its_packs_containers_and_no_other(gate):
    status, said = gate("GET", "/v1.45/containers/json?all=1")
    assert status == 200 and [row["Names"] for row in json.loads(said)] == [["mine"]]
    assert gate("GET", "/_ping")[0] == 200


@pytest.mark.parametrize("verb", ["start", "stop", "restart", "kill"])
def test_it_runs_its_own_container_by_id_and_says_the_others_is_not_there(gate, verb):
    assert gate("POST", f"/v1.45/containers/mine/{verb}", {"Binds": ["/:/host"]})[0] == 204
    assert _reached(verb) == [f"/v1.45/containers/aaa1/{verb}"]
    assert Daemon.seen[-1][2] == b""  # no body of the lane's goes with it
    assert gate("POST", f"/v1.45/containers/theirs/{verb}")[0] == 404
    assert _reached(verb) == [f"/v1.45/containers/aaa1/{verb}"]


def test_an_exec_is_never_privileged_and_carries_only_what_the_gate_names(gate):
    asked = {"Cmd": ["ls"], "privileged": True, "Privileged": True, "HostConfig": {"Binds": ["/:/host"]}}
    assert gate("POST", "/v1.45/containers/mine/exec", asked)[0] == 201
    assert json.loads(Daemon.seen[-1][2]) == {"Cmd": ["ls"], "Privileged": False}
    assert gate("POST", "/v1.45/containers/theirs/exec", asked)[0] == 404


def test_the_input_of_an_exec_reaches_it_and_only_an_exec_made_here_starts(gate):
    assert gate("POST", "/v1.45/exec/e1f2/start", {})[0] == 404
    gate("POST", "/v1.45/containers/mine/exec", {"Cmd": ["cat"]})
    status, said = gate("POST", "/v1.45/exec/e1f2/start", {"Tty": False}, more=b"hello\n")
    assert (status, said) == (101, b"got hello\n")


@pytest.mark.parametrize(
    "method, path",
    [
        ("POST", "/v1.45/containers/create"),
        ("POST", "/v1.45/images/create?fromImage=alpine"),
        ("POST", "/v1.45/build"),
        ("POST", "/v1.45/volumes/create"),
        ("POST", "/v1.45/containers/mine/attach"),
        ("POST", "/v1.45/containers/mine/update"),
        ("DELETE", "/v1.45/containers/mine"),
        ("PUT", "/v1.45/containers/mine/archive?path=/"),
        ("GET", "/v1.45/containers/mine/archive?path=/"),
        ("GET", "/v1.45/containers/mine/export"),
        ("GET", "/v1.45/info"),
        ("GET", "/v1.45/containers/%74heirs/json"),
        ("GET", "/v1.45/containers/mine/../theirs/json"),
    ],
)
def test_everything_else_is_refused_and_never_reaches_docker(gate, method, path):
    status, said = gate(method, path, {})
    assert status == 403 and b"message" in said
    assert Daemon.seen == []


def test_a_second_request_sent_along_is_never_passed_on(gate):
    smuggled = b"POST /v1.45/containers/create HTTP/1.1\r\nContent-Length: 2\r\n\r\n{}"
    with contextlib.suppress(ConnectionError):
        gate("POST", "/v1.45/containers/mine/start", None, more=smuggled)
    assert not _reached("create")


def test_a_pack_names_its_containers_by_their_labels(two_packs):
    assert docker_gate.rules("acme") == ["cockpit.pack=acme"]
    with open(two_packs["acme"]["pack"], "a", encoding="utf-8") as handle:
        handle.write('\nbarrier:\n  containers: ["com.docker.compose.project=acme-slot-*"]\n')
    assert docker_gate.rules("acme") == ["cockpit.pack=acme"]  # read by the person's setup, not by a running gate
    barrier.pin_all()
    wanted = docker_gate.rules("acme")
    assert docker_gate.owned({"com.docker.compose.project": "acme-slot-2"}, wanted)
    assert not docker_gate.owned({"com.docker.compose.project": "bravo-slot-2", "cockpit.pack": "acme"}, wanted)


@pytest.mark.parametrize("rule", ["cockpit.pack=*", "cockpit.pack", "=x"])
def test_a_rule_that_would_take_every_container_is_refused(two_packs, rule):
    with open(two_packs["acme"]["pack"], "a", encoding="utf-8") as handle:
        handle.write(f'\nbarrier:\n  containers: ["{rule}"]\n')
    with pytest.raises(CockpitError, match="barrier.containers"), paths.use_pack("acme"):
        load(paths.pack_path())


def test_it_is_started_once_when_two_packs_are_bound_and_answers(two_packs, monkeypatch, tmp_path):
    assert docker_gate.ensure("acme") == "none needed"  # no barrier, no gate
    bar()
    folder = tempfile.mkdtemp(prefix="gate-", dir="/tmp")  # noqa: S108
    real = f"{folder}/real"
    open(real, "w").close()
    monkeypatch.setenv("DOCKER_HOST", "unix://" + real)
    monkeypatch.setattr(docker_gate, "socket_path", lambda pack: f"{folder}/{pack}")
    started = []
    monkeypatch.setattr(docker_gate.subprocess, "Popen", lambda argv, **kw: started.append(argv))
    monkeypatch.setattr(docker_gate, "answering", lambda path: bool(started))
    try:
        assert docker_gate.ensure("acme") == "started"
        assert docker_gate.ensure("acme") == "running"
        assert [argv[2] for argv in started] == ["acme"] and started[0][1].endswith("hooks/docker_gate.py")
        monkeypatch.setattr(docker_gate, "answering", lambda path: False)
        with pytest.raises(CockpitError, match="did not start"):
            docker_gate.ensure("bravo", wait=0.1)
    finally:
        shutil.rmtree(folder)


def test_one_pack_needs_no_gate(env):
    assert docker_gate.ensure("acme") == "none needed"


def test_the_barrier_puts_the_packs_gate_in_dockers_place(two_packs, monkeypatch):
    from cockpitlib import barrier

    folder = tempfile.mkdtemp(prefix="gate-", dir="/tmp")  # noqa: S108
    monkeypatch.setattr(docker_gate, "socket_path", lambda pack: f"{folder}/{pack}")
    monkeypatch.setattr(barrier, "unavailable", lambda: "")
    monkeypatch.setattr(barrier, "PRIVATE", ())
    try:
        without = barrier.command("acme")
        assert docker_gate.INSIDE not in without and "unix://" + docker_gate.INSIDE in without
        open(f"{folder}/acme", "w").close()
        made = barrier.command("acme")
        assert made[made.index(docker_gate.INSIDE) - 2 :][:3] == ["--bind", f"{folder}/acme", docker_gate.INSIDE]
    finally:
        shutil.rmtree(folder)


def test_an_exec_made_here_is_read_resized_and_started_detached(gate):
    gate("POST", "/v1.45/containers/mine/exec", {"Cmd": ["ls"]})
    assert gate("GET", "/v1.45/exec/e1f2/json")[0] == 200
    assert gate("POST", "/v1.45/exec/e1f2/resize?h=2&w=3")[0] == 204
    assert gate("POST", "/v1.45/exec/e1f2/start", {"Detach": True, "Extra": 1})[0] == 204
    assert json.loads(Daemon.seen[-1][2]) == {"Detach": True}


def test_it_reads_a_container_of_its_own_and_passes_dockers_refusal_of_a_start(gate):
    assert gate("GET", "/v1.45/containers/mine/json")[0] == 200
    assert gate("POST", "/v1.45/containers/nobody/start")[0] == 404
    gate("POST", "/v1.45/containers/mine/exec", {"Cmd": ["ls"]})
    assert gate("POST", "/v1.45/exec/e1f2/start", {"Tty": True})[0] == 101


@pytest.mark.parametrize(
    "head",
    [
        "POST /v1.45/containers/mine/start HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n",
        "POST /v1.45/containers/mine/exec HTTP/1.1\r\nContent-Length: 99999999\r\n\r\n",
        "POST /v1.45/containers/mine/exec HTTP/1.1\r\nContent-Length: 2\r\n\r\n[]",
        "POST /v1.45/containers/mine/exec HTTP/1.1\r\nContent-Length: 1\r\n\r\n{",
    ],
)
def test_a_request_the_gate_cannot_read_whole_is_refused(gate, head):
    status, said = gate("GET", "/_nothing", raw=head.encode())
    assert status == 403 and b"message" in said and not _reached("/start") and not _reached("/exec")


def test_a_daemon_that_is_not_there_is_said_and_not_waited_for(two_packs):
    folder = tempfile.mkdtemp(prefix="gate-", dir="/tmp")  # noqa: S108
    server = docker_gate.Gate(f"{folder}/gate", "acme", f"{folder}/gone")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with socket.socket(socket.AF_UNIX) as lane:
            lane.connect(f"{folder}/gate")
            lane.sendall(b"GET /v1.45/containers/json HTTP/1.1\r\n\r\n")
            assert lane.recv(64).startswith(b"HTTP/1.1 502")
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(folder)


def test_one_gate_of_a_pack_runs_at_a_time_and_ends_when_its_program_changes(two_packs, monkeypatch):
    folder = tempfile.mkdtemp(prefix="gate-", dir="/tmp")  # noqa: S108
    monkeypatch.setattr(docker_gate, "socket_path", lambda pack: f"{folder}/{pack}")
    open(f"{folder}/acme", "w").close()  # a socket left by a gate that was killed
    running = threading.Thread(target=docker_gate.serve, args=("acme",), daemon=True)
    try:
        running.start()
        deadline = time.monotonic() + 10
        while not docker_gate.answering(f"{folder}/acme") and time.monotonic() < deadline:
            time.sleep(0.02)
        assert docker_gate.answering(f"{folder}/acme")
        docker_gate.serve("acme")  # the second one returns at once
        real = docker_gate.os.stat
        monkeypatch.setattr(
            docker_gate.os,
            "stat",
            lambda path, *a, **k: real("/") if path == docker_gate.__file__ else real(path, *a, **k),
        )
        running.join(timeout=10)
        assert not running.is_alive()
    finally:
        shutil.rmtree(folder)


def test_a_gate_whose_address_would_not_fit_a_socket_is_refused(two_packs, monkeypatch):
    monkeypatch.setattr(docker_gate, "socket_path", lambda pack: "/tmp/" + "x" * 200)
    with pytest.raises(CockpitError, match="too long"):
        docker_gate.serve("acme")
    assert not docker_gate.answering("/tmp/" + "x" * 200)


def test_a_process_without_the_shells_variables_uses_the_socket_setup_saw(env, monkeypatch):
    monkeypatch.setenv("DOCKER_HOST", "unix:///elsewhere/docker.sock")
    docker_gate.record_upstream()
    monkeypatch.delenv("DOCKER_HOST")
    assert docker_gate.upstream() == "/elsewhere/docker.sock"
    monkeypatch.setenv("DOCKER_HOST", "unix://" + docker_gate.INSIDE)  # a lane's own, inside: never the real one
    docker_gate.record_upstream()
    assert docker_gate.upstream() == "/elsewhere/docker.sock"
