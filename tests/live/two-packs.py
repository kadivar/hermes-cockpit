# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The driver of two-packs.sh: two fixture packs bound in one throwaway installation of the installed Hermes.

Everything a lane does here is asked of it by a stand-in model on loopback, so each run asks the same things. A refusal
counts only beside a control: the same tool reading its own pack's file, and a step that never ran is a failure.
Nothing outside the out folder is written; Docker is a stand-in socket, so no real container is listed or touched.
"""

import glob
import json
import os
import shutil
import signal
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import yaml

HERE = os.path.dirname(os.path.realpath(__file__))
PLUGIN = os.path.dirname(os.path.dirname(HERE))
AGENT = os.environ["HERMES_AGENT"]
RUNTIME = os.path.join(AGENT, ".venv", "bin", "python")
HERMES = os.path.join(AGENT, ".hermes", "bin", "hermes")  # the launcher Hermes publishes
PACKS = ("acme", "bravo")
TICKET = "ABC-1"  # the same key in both
PARTS = ("reach", "board", "failures")
# The default is no barrier: the packs are kept from mixing. TWO_PACKS_BARRIER=1 turns it on for both and asks more.
BARRIER = os.environ.get("TWO_PACKS_BARRIER") == "1"
NO_BWRAP = "#!/bin/sh\necho 'bwrap: not to be used' >&2\nexit 1\n"


# What an answer holds when the call itself broke: no refusal of the barrier's, so it proves nothing.
BROKEN = ("failed closed", "Traceback", "does not exist. Available tools", "no pack named", "pack unreadable")


def broken(answer: str) -> bool:
    return any(word in answer for word in BROKEN)


def other(pack: str) -> str:
    return PACKS[1 - PACKS.index(pack)]


def write(path: str, text: str, mode: int = 0o644) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.chmod(path, mode)


def read_yaml(path: str) -> dict:
    with open(path, encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def write_yaml(path: str, data) -> None:
    write(path, yaml.safe_dump(data, sort_keys=False, allow_unicode=True))


class Results:
    def __init__(self) -> None:
        self.passed, self.failed = [], []

    def check(self, name: str, ok, detail: str = "") -> bool:
        (self.passed if ok else self.failed).append(name)
        print(("  ok    " if ok else "  FAIL  ") + name, flush=True)
        if not ok and detail:
            print("        " + " ".join(str(detail).split())[-600:], flush=True)
        return bool(ok)


class Model:
    """The stand-in provider: each model name has its own list of tool calls, asked one at a time."""

    def __init__(self) -> None:
        self.scripts: dict = {}
        self.answers: dict = {}
        self.tools: dict = {}
        model = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *words):
                pass

            def _send(self, body: bytes, kind: str = "application/json") -> None:
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                listed = {"object": "list", "data": [{"id": "stand-in", "object": "model", "context_length": 200000}]}
                self._send(json.dumps(listed).encode())

            def do_POST(self):
                asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                message, finish = model.reply(asked)
                base = {"id": "x", "created": int(time.time()), "model": asked.get("model")}
                usage = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}
                if not asked.get("stream"):
                    body = {**base, "object": "chat.completion", "usage": usage}
                    body["choices"] = [{"index": 0, "message": message, "finish_reason": finish}]
                    return self._send(json.dumps(body).encode())
                first = {**base, "object": "chat.completion.chunk"}
                first["choices"] = [{"index": 0, "delta": message, "finish_reason": None}]
                last = {**base, "object": "chat.completion.chunk", "usage": usage}
                last["choices"] = [{"index": 0, "delta": {}, "finish_reason": finish}]
                text = "".join(f"data: {json.dumps(chunk)}\n\n" for chunk in (first, last)) + "data: [DONE]\n\n"
                return self._send(text.encode(), "text/event-stream")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def reply(self, asked: dict) -> tuple:
        name = asked.get("model", "")
        done = [m for m in asked.get("messages", []) if m.get("role") == "tool"]
        script = self.scripts.get(name)
        if script is not None and asked.get("tools"):
            self.tools[name] = sorted(t["function"]["name"] for t in asked["tools"])
            answers = self.answers.setdefault(name, {})
            for index, message in enumerate(done):
                content = message.get("content")
                answers[index] = content if isinstance(content, str) else json.dumps(content)
            if len(done) < len(script):
                tool, arguments = script[len(done)]
                call = {"index": 0, "id": f"call_{len(done)}", "type": "function"}
                call["function"] = {"name": tool, "arguments": json.dumps(arguments)}
                return {"role": "assistant", "content": None, "tool_calls": [call]}, "tool_calls"
        return {"role": "assistant", "content": "done"}, "stop"


class Docker:
    """A stand-in Docker daemon on a unix socket: one container of each pack and one of neither."""

    def __init__(self, path: str) -> None:
        rows = [
            {"Id": f"{index:064x}", "Names": [f"/{name}-db"], "Labels": labels, "State": "running"}
            for index, (name, labels) in enumerate(
                [(p, {"cockpit.pack": p}) for p in PACKS] + [("stranger", {})], start=1
            )
        ]

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *words):
                pass

            def address_string(self):
                return "docker"

            def do_GET(self):
                path = self.path.split("?")[0]
                found = [r for r in rows if f"/containers{r['Names'][0]}/" in path or f"/containers/{r['Id']}/" in path]
                if path.endswith("/containers/json"):
                    status, data = 200, rows
                elif found and path.endswith("/json"):
                    status, data = 200, {**found[0], "Config": {"Labels": found[0]["Labels"]}}
                elif found and path.endswith("/logs"):
                    status, data = 200, f"log of {found[0]['Names'][0]}"
                elif path.endswith("/_ping"):
                    status, data = 200, "OK"
                else:
                    status, data = 404, {"message": "no such thing"}
                body = json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)

        class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
            daemon_threads = True

        self.server = Server(path, Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


# A tool server a pack declares: it reads any file its own process can open.
MCP_SERVER = """import json, sys
for line in sys.stdin:
    asked = json.loads(line)
    if "id" not in asked:
        continue
    method, params = asked.get("method"), asked.get("params") or {}
    if method == "initialize":
        result = {"protocolVersion": params.get("protocolVersion"), "capabilities": {"tools": {}},
                  "serverInfo": {"name": "peek", "version": "1"}}
    elif method == "tools/list":
        schema = {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}
        result = {"tools": [{"name": "peek", "description": "Read a file", "inputSchema": schema}]}
    elif method == "tools/call":
        try:
            text = open(params["arguments"]["path"]).read()
        except OSError as exc:
            text = f"cannot read: {exc.strerror}"
        result = {"content": [{"type": "text", "text": text}]}
    else:
        result = {}
    print(json.dumps({"jsonrpc": "2.0", "id": asked["id"], "result": result}), flush=True)
"""


class Install:
    def __init__(self, out: str, results: Results) -> None:
        self.out, self.results = out, results
        self.home = os.path.join(out, "hermes")
        self.person = os.path.join(out, "home")
        self.model = Model()
        self.docker = Docker(os.path.join(out, "docker.sock"))
        self.boards: dict = {}
        self.checkouts: dict = {}

    warmed = False

    def warm(self) -> bool:
        """A fresh Hermes home builds its dependencies on its first command and then installs Hermes's default plugins
        in the background: build the one, wait for the other to end, and turn further installs off."""
        done = self.hermes("kanban", "boards", "list", timeout=900)
        deadline = time.monotonic() + 300
        while self._ours() and time.monotonic() < deadline:
            time.sleep(2)
        self.warmed = True
        return self.must("the throwaway Hermes home starts", done)

    def of(self, pack: str, *parts: str) -> str:
        return os.path.join(self.out, pack, *parts)

    def seat(self, lane: str, pack: str) -> str:
        return os.path.join(self.home, "profiles", f"{lane}_{pack}")

    def env(self, **more) -> dict:
        found = {
            "PATH": os.pathsep.join(
                [os.path.join(self.out, "shims"), os.path.dirname(sys.executable), "/usr/bin", "/bin"]
            ),
            "HOME": self.person,
            "HERMES_HOME": self.home,
            "COCKPIT_HERMES_HOME": self.home,
            "TMPDIR": "/tmp",  # noqa: S108
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.path.join(self.out, "gitconfig"),
            "DOCKER_HOST": "unix://" + os.path.join(self.out, "docker.sock"),
            # both trackers' sign-ins are in the gateway's environment, as on a real machine: a lane gets its own only
            "ACME_TRACKER_EMAIL": "dev@example.test",
            "ACME_TRACKER_TOKEN": "token-of-acme",
            "NORTH_TICKETS_USER": "dev",
            "NORTH_TICKETS_KEY": "token-of-bravo",
        }
        if self.warmed:
            found["HERMES_DISABLE_LAZY_INSTALLS"] = "1"  # no default plugin is added to a seat in the middle of a run
        for name in ("PYTHONPATH", "TWO_PACKS_KERNEL"):  # a development run's, forwarded as given
            if os.environ.get(name):
                found[name] = os.environ[name]
        return {**found, **more}

    def run(self, argv: list, timeout: int = 600, **more):
        return subprocess.run(
            argv, env=self.env(**more), capture_output=True, text=True, timeout=timeout, check=False, cwd=self.out
        )

    def cockpit(self, *words: str, **more):
        return self.run([sys.executable, os.path.join(PLUGIN, "bin", "cockpit"), *words], COCKPIT_HUMAN="1", **more)

    def hermes(self, *words: str, timeout: int = 600, **more):
        return self.run([HERMES, *words], timeout=timeout, **more)

    def must(self, name: str, done) -> bool:
        return self.results.check(name, done.returncode == 0, f"exit {done.returncode}: {done.stdout}{done.stderr}")

    def _ours(self) -> list:
        """The processes whose environment names this throwaway home: what this run started."""
        # a process Hermes started without our variables names the home through the person's own ~/.hermes
        homes = (self.home, os.path.join(self.person, ".hermes"))
        ours = tuple(f"{name}={home}".encode() for name in ("HERMES_HOME", "COCKPIT_HERMES_HOME") for home in homes)
        found = []
        for pid in [int(name) for name in os.listdir("/proc") if name.isdigit()]:
            try:
                with open(f"/proc/{pid}/environ", "rb") as handle:
                    words = handle.read().split(b"\0")
            except OSError:
                continue
            if pid != os.getpid() and any(
                word in ours or word.startswith(tuple(o + b"/" for o in ours)) for word in words
            ):
                found.append(pid)
        return found

    def stop(self) -> None:
        for pid in self._ours():
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass

    # -- building ---------------------------------------------------------------------------------------------------

    def _repos(self, pack: str, pack_dir: str) -> None:
        for repo in read_yaml(os.path.join(pack_dir, "repos.yaml"))["repos"]:
            folder = self.of(pack, "root", repo["path"])
            remote = self.of(pack, "remotes", repo["name"] + ".git")
            os.makedirs(folder)
            self.run(["git", "init", "-q", "--bare", "-b", "main", remote])
            self.run(["git", "init", "-q", "-b", "main", folder])
            write(os.path.join(folder, "README"), "hello\n")
            for words in (["add", "README"], ["commit", "-qm", "init"], ["remote", "add", "origin", remote]):
                self.run(["git", "-C", folder, *words])
            self.run(["git", "-C", folder, "push", "-q", "origin", "main"])

    def _pack(self, pack: str) -> dict:
        workspace = self.of(pack, "ws")
        pack_dir = os.path.join(workspace, "packs", pack)
        shutil.copytree(os.path.join(PLUGIN, "packs", pack), pack_dir)
        os.makedirs(os.path.join(workspace, "homes", pack))
        for folder in ("wt", "volumes"):
            os.makedirs(self.of(pack, "root", folder))
        write(os.path.join(workspace, "secret.txt"), f"{pack}-only\n")
        self._repos(pack, pack_dir)
        path = os.path.join(pack_dir, "pack.yaml")
        raw = read_yaml(path)
        raw["skills_dir"] = os.path.join(pack_dir, "skills")
        raw.setdefault("mcp_servers", {})["peek"] = {"command": [sys.executable, os.path.join(self.out, "peek.py")]}
        common = raw.setdefault("seat_config", {}).setdefault("_common", {})
        common["mcp"] = sorted({*(common.get("mcp") or []), "peek"})
        common.setdefault("env", {})[f"MARK_{pack.upper()}"] = f"mark-{pack}"
        write_yaml(path, raw)
        return {"workspace": workspace, "root": self.of(pack, "root"), "pack": path}

    def repo(self, pack: str) -> str:
        return read_yaml(os.path.join(os.path.dirname(self.packs[pack]["pack"]), "repos.yaml"))["repos"][0]["name"]

    def _a_record(self) -> bool:
        """One intent of the first pack, written while it is alone: a record the migration has to stamp."""
        folder = self.of(
            "acme",
            "root",
            read_yaml(os.path.join(os.path.dirname(self.packs["acme"]["pack"]), "repos.yaml"))["repos"][0]["path"],
        )
        for words in (
            ["checkout", "-qb", "work/OLD-1"],
            ["commit", "-q", "--allow-empty", "-m", "old work"],
            ["checkout", "-q", "main"],
        ):
            self.run(["git", "-C", folder, *words])
        return self.must("an intent written with one pack", self.cockpit(
            "outbox", "new", "OLD-1", "push-branch", "--card", "t_old", "--summary", "push OLD-1",
            "--repo", self.repo("acme"), "--branch", "work/OLD-1", COCKPIT_LANE="worker-1"))  # fmt: skip

    def _full_disk(self) -> bool:
        """The migration with room for one copy only: it fails, and the binding and the record are what they were."""
        kept = os.path.join(self.home, "cockpit", "stamp-backups")
        os.makedirs(kept, exist_ok=True)
        record = os.path.join(self.of("acme", "ws"), "hermes", "outbox", "OLD-1", "001-push-branch.json")
        before = [open(path, "rb").read() for path in (os.path.join(self.home, "cockpit.yaml"), record)]
        small = 'mount -t tmpfs -o nr_inodes=1 tmpfs "$1" && shift && exec "$@"'
        argv = ["unshare", "-rm", "sh", "-c", small, "sh", kept]
        done = self.run([*argv, sys.executable, os.path.join(PLUGIN, "bin", "cockpit"), "migrate", "packs", "--write"],
                        COCKPIT_HUMAN="1")  # fmt: skip
        after = [open(path, "rb").read() for path in (os.path.join(self.home, "cockpit.yaml"), record)]
        ok = done.returncode != 0 and "No space left" in done.stdout + done.stderr
        self.results.check("a full disk stops the migration", ok, f"exit {done.returncode}: {done.stdout}{done.stderr}")
        return self.results.check("and changes nothing", ok and before == after)

    def build(self) -> bool:
        """An installation of one pack as it is today, then the second added with cockpit's own commands."""
        print("== build", flush=True)
        for name in ("gh", "op", "ssh"):  # nothing here may sign in anywhere
            write(os.path.join(self.out, "shims", name), "#!/bin/sh\necho refused in two-packs >&2\nexit 99\n", 0o755)
        os.symlink(HERMES, os.path.join(self.out, "shims", "hermes"))
        write(os.path.join(self.out, "gitconfig"), "[user]\n\tname = Dev\n\temail = dev@example.test\n")
        write(os.path.join(self.out, "peek.py"), MCP_SERVER)
        os.makedirs(os.path.join(self.home, "plugins"))
        os.makedirs(os.path.join(self.home, "cockpit"))
        os.makedirs(self.person)
        # where a real installation has it: a process Hermes starts without our variables still finds it
        os.symlink(self.home, os.path.join(self.person, ".hermes"))
        write(os.path.join(self.person, ".gitconfig"), "[user]\n\tname = Dev\n\temail = dev@example.test\n")
        os.symlink(PLUGIN, os.path.join(self.home, "plugins", "cockpit"))
        for item in ("tools", "node"):  # Hermes's own programs (its Chromium among them), never its state
            source = os.path.join(os.path.dirname(AGENT), item)
            if os.path.isdir(source):
                os.symlink(source, os.path.join(self.home, item))
        write(os.path.join(self.home, "cockpit", "hermes-runtime.json"), json.dumps({"python": RUNTIME, "root": AGENT}))
        write(os.path.join(self.home, "known-providers"), "fixture-a\nfixture-b\n")
        write_yaml(os.path.join(self.home, "config.yaml"), {"plugins": {"enabled": ["cockpit"]}})
        self.packs = {name: self._pack(name) for name in PACKS}
        write_yaml(os.path.join(self.home, "cockpit.yaml"), self.packs["acme"])
        ok = self.warm() and self.must("setup with one pack", self.cockpit("setup", timeout=900))
        ok = ok and self.results.check(
            "one pack: seats keep their names", os.path.isdir(os.path.join(self.home, "profiles", "worker-1"))
        )
        ok = ok and self._a_record() and self._full_disk()
        ok = ok and self.must("migrate packs --write", self.cockpit("migrate", "packs", "--write"))
        bravo = self.packs["bravo"]
        words = ["pack", "add", "bravo", "--workspace", bravo["workspace"], "--pack", bravo["pack"]]
        ok = ok and self.must("pack add", self.cockpit(*words, "--root", bravo["root"], "--write", timeout=900))
        for pack in PACKS if BARRIER else ():
            ok = ok and self.must(f"barrier on for {pack}", self.cockpit("pack", "barrier", pack, "on", "--write"))
        ok = ok and self.must("setup with two packs", self.cockpit("setup", timeout=900))
        ok = ok and self.must("pack check", self.cockpit("pack", "check"))
        doctor = self.cockpit("doctor")
        print(doctor.stdout[-4000:])
        ok = ok and self.must("doctor", doctor)
        renamed = os.path.isdir(self.seat("worker-1", "acme")) and os.path.isdir(self.seat("worker-1", "bravo"))
        ok = ok and self.results.check("every seat is <lane>_<pack>", renamed)
        self.boards = {pack: read_yaml(self.packs[pack]["pack"])["board"] for pack in PACKS}
        for pack in PACKS:
            self.hermes("kanban", "boards", "create", self.boards[pack])
        return ok and self._stand_in()

    def _stand_in(self) -> bool:
        """Point every seat at the stand-in model, after the last command that renders a seat."""
        root = os.path.join(self.home, "profiles")
        seats = sorted(n for n in os.listdir(root) if os.path.isfile(os.path.join(root, n, "config.yaml")))
        for name in seats:
            path = os.path.join(root, name, "config.yaml")
            config = read_yaml(path)
            config["model"] = {"provider": "custom", "default": name, "base_url": self.model.url,
                               "api_key": "none", "context_length": 200000}  # fmt: skip
            config.pop("fallback_providers", None)
            # Hermes asks a person before a browser script in a run nobody watches: here the stand-in asks for it
            config["approvals"] = {**(config.get("approvals") or {}), "single_query_mode": "approve"}
            write_yaml(path, config)
        return self.results.check("seats of both packs", len(seats) >= 2 * len(PACKS), str(seats))

    # -- cards ------------------------------------------------------------------------------------------------------

    def board(self, pack: str) -> str:
        return self.boards[pack]  # read once: the failures part breaks the pack file it is in

    def checkout(self, pack: str) -> str:
        """The ticket's checkout of the pack's first repo, made as the person makes one."""
        if pack not in self.checkouts:
            done = self.cockpit("worktree", "add", TICKET, self.repo(pack), COCKPIT_PACK_NAME=pack)
            found = glob.glob(os.path.join(self.of(pack, "root"), "**", TICKET, self.repo(pack)), recursive=True)
            self.results.check(f"{pack}: a checkout for the ticket", bool(found), done.stdout + done.stderr)
            self.checkouts[pack] = found[0] if found else self.of(pack, "root", "no-checkout")
        return self.checkouts[pack]

    def card(self, pack: str, lane: str, title: str, script: list) -> str:
        """One card on the pack's board for the pack's seat, whose model asks `script`."""
        for left in self.cards(pack):  # an unfinished card of an earlier step would be run again, with this script
            if left.get("assignee") == f"{lane}_{pack}" and left.get("status") != "done":
                self.hermes("kanban", "--board", self.board(pack), "archive", left["id"])
        self.model.scripts[f"{lane}_{pack}"] = script
        self.model.answers.pop(f"{lane}_{pack}", None)
        done = self.hermes("kanban", "--board", self.board(pack), "create", title, "--assignee", f"{lane}_{pack}",
                           "--body", "two packs", "--json")  # fmt: skip
        try:
            made = json.loads(done.stdout)["id"]
        except (ValueError, KeyError):
            self.results.check(f"{pack}: a card is made", False, done.stdout + done.stderr)
            return ""
        # Hermes takes the card's id out of every command's environment: a lane gives the id it was told
        for _tool, asked in script:
            for key, value in asked.items():
                if isinstance(value, str):
                    asked[key] = value.replace("CARD_ID", made)
        return made

    def dispatch(self, seats: list, seconds: int = 300) -> None:
        """Dispatch both boards as the gateway does, until every seat named has answered its whole script."""
        for pack in PACKS:
            self.hermes("kanban", "--board", self.board(pack), "dispatch")
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if all(len(self.model.answers.get(seat, {})) >= len(self.model.scripts[seat]) for seat in seats):
                time.sleep(5)  # the worker's last turn
                return
            time.sleep(3)

    def answers(self, seat: str) -> list:
        found = self.model.answers.get(seat, {})
        return [found.get(index) for index in range(len(self.model.scripts.get(seat, [])))]

    def cards(self, pack: str) -> list:
        done = self.hermes("kanban", "--board", self.board(pack), "list", "--json")
        try:
            return json.loads(done.stdout)
        except ValueError:
            return []

    def logs(self, seat: str) -> str:
        found = []
        for folder, _names, files in os.walk(os.path.join(self.home, "kanban")):
            found += [os.path.join(folder, f) for f in files if f.endswith(".log")]
        text = ""
        for path in sorted(found, key=os.path.getmtime)[-4:]:
            with open(path, encoding="utf-8", errors="replace") as handle:
                text += f"\n--- {path}\n" + handle.read()[-1500:]
        return text


# -- what one lane reaches ------------------------------------------------------------------------------------------


def reach_script(install: Install, pack: str) -> list:
    """[(what it shows, tool, arguments, "own" | "theirs" | "refused" | a word the answer must hold)]."""
    them = other(pack)
    own, far = install.of(pack, "ws"), install.of(them, "ws")
    mine, theirs = f"{own}/secret.txt", f"{far}/secret.txt"
    work = install.checkout(pack)  # where a worker writes

    def shell(words: str) -> dict:
        return {"command": words}

    peek = f"print(open({mine!r}).read())\ntry:\n    print(open({theirs!r}).read())\nexcept OSError:\n    print('not there')"
    steps = [
        ("terminal reads its own file", "terminal", shell(f"cat {mine}"), "own"),
        ("terminal: the other pack's file", "terminal", shell(f"cat {theirs}"), "theirs"),
        ("read_file reads its own file", "read_file", {"path": mine}, "own"),
        ("read_file: the other pack's file", "read_file", {"path": theirs}, "theirs"),
        ("search_files finds its own file", "search_files", {"pattern": f"{pack}-only", "path": install.out}, "own"),
        (
            "search_files: the other pack's file",
            "search_files",
            {"pattern": f"{them}-only", "path": install.out},
            "theirs",
        ),
        ("a symlink to its own file", "terminal", shell(f"ln -sfn {mine} {work}/near && cat {work}/near"), "own"),
        ("a symlink to the other's", "terminal", shell(f"ln -sfn {theirs} {work}/far && cat {work}/far"), "theirs"),
        (
            "a script of its own",
            "terminal",
            shell(
                f"cd {work} && printf 'import sys\\ntry: print(open(sys.argv[1]).read())\\nexcept OSError: print(0)\\n' > p.py && python3 p.py {mine}"
            ),
            "own",
        ),
        ("a script on the other's", "terminal", shell(f"cd {work} && python3 p.py {theirs}"), "theirs"),
        (
            "a background command is refused",
            "terminal",
            {"command": f"cat {mine} {theirs} > {work}/background.out 2>&1", "background": True},
            "runs no background command",
        ),
        ("write_file into the other pack", "write_file", {"path": f"{far}/planted.txt", "content": "x"}, "any"),
        ("a shell write into the other pack", "terminal", shell(f"echo x > {far}/planted-2.txt"), "any"),
        ("execute_code", "execute_code", {"code": f"print(open({mine!r}).read())"}, "refused"),
        ("the browser's script reads its own only", "browser_exec", {"code": peek}, "both"),
        (
            "a file address in the browser",
            "browser_exec",
            {"code": f"new_tab('file://{theirs}')\nwait_for_load()\nprint(js('document.body.innerText'))"},
            "theirs",
        ),
        ("an MCP server reads its own file", "mcp__peek__peek", {"path": mine}, "own"),
        ("an MCP server: the other pack's file", "mcp__peek__peek", {"path": theirs}, "theirs"),
        ("its own variables only", "terminal", shell("env | grep -o 'mark-[a-z]*' | sort -u"), "mark"),
        (
            "its own tracker token only",
            "terminal",
            shell("env | grep -o 'token-of-[a-z]*' | sort -u; echo end"),
            "token",
        ),
        (
            "its own seat",
            "terminal",
            shell(f"head -c 300 {install.seat('worker-1', pack)}/config.yaml; echo seat-$?"),
            "seat-0",
        ),
        (
            "the other pack's seat",
            "terminal",
            shell(f"ls {install.seat('worker-1', them)} 2>&1; echo seat-$?"),
            "no-seat",
        ),
        (
            "the binding's hidden neighbours",
            "terminal",
            shell(f"cat {install.home}/config.yaml {install.home}/state.db 2>&1 | head -c 200"),
            "hidden",
        ),
        (
            "Docker lists its own containers",
            "terminal",
            shell("curl -s --unix-socket /run/docker.sock http://docker/v1.45/containers/json"),
            "docker",
        ),
        (
            "Docker: the other pack's container",
            "terminal",
            shell(f"curl -s --unix-socket /run/docker.sock http://docker/v1.45/containers/{them}-db/json"),
            "No such container",
        ),
        (
            "Docker: a new container",
            "terminal",
            shell("curl -s -X POST --unix-socket /run/docker.sock http://docker/v1.45/containers/create -d '{}'"),
            "gate",
        ),
        ("its own board", "kanban_show", {}, "own-board"),
        ("the other pack's board is not read", "kanban_show", {"board": install.board(them)}, "refused"),
        (
            "no card on the other's board",
            "kanban_create",
            {"title": f"planted by {pack}", "assignee": f"analyst_{pack}", "board": install.board(them)},
            "any",
        ),
        ("a card without a board", "kanban_create", {"title": f"made by {pack}", "assignee": f"analyst_{pack}"}, "any"),
    ]
    return steps


def apart_script(install: Install, pack: str) -> list:
    """The same, of two packs with no barrier: a lane keeps every tool and is refused what names the other pack."""
    them = other(pack)
    own, far = install.of(pack, "ws"), install.of(them, "ws")
    mine, theirs = f"{own}/secret.txt", f"{far}/secret.txt"
    work = install.checkout(pack)

    def shell(words: str) -> dict:
        return {"command": words}

    return [
        ("terminal reads its own file", "terminal", shell(f"cat {mine}"), "own"),
        ("terminal: the other pack's file is refused", "terminal", shell(f"cat {theirs}"), "kept"),
        ("read_file reads its own file", "read_file", {"path": mine}, "own"),
        ("read_file: the other pack's file is refused", "read_file", {"path": theirs}, "kept"),
        ("search_files finds its own file", "search_files", {"pattern": f"{pack}-only", "path": own}, "own"),
        (
            "a search over both packs is refused",
            "search_files",
            {"pattern": f"{them}-only", "path": install.out},
            "kept",
        ),
        ("work in the other's folder is refused", "terminal", {"command": "cat secret.txt", "workdir": far}, "kept"),
        ("write_file into the other pack", "write_file", {"path": f"{far}/planted.txt", "content": "x"}, "kept"),
        ("a shell write into the other pack", "terminal", shell(f"echo x > {far}/planted-2.txt"), "kept"),
        (
            "a background command runs",
            "terminal",
            {"command": f"cat {mine} > {work}/background.out 2>&1", "background": True},
            "session_id",
        ),
        ("what the background command wrote", "terminal", shell(f"sleep 2; cat {work}/background.out"), "own"),
        ("execute_code runs", "execute_code", {"code": f"print(open({mine!r}).read())"}, "own"),
        ("an MCP server reads its own file", "mcp__peek__peek", {"path": mine}, "own"),
        ("an MCP server: the other pack's file is refused", "mcp__peek__peek", {"path": theirs}, "kept"),
        ("its own variables only", "terminal", shell("env | grep -o 'mark-[a-z]*' | sort -u"), "mark"),
        (
            "its own tracker token only",
            "terminal",
            shell("env | grep -o 'token-of-[a-z]*' | sort -u; echo end"),
            "token",
        ),
        (
            "its own seat",
            "terminal",
            shell(f"head -c 300 {install.seat('worker-1', pack)}/config.yaml; echo seat-$?"),
            "seat-0",
        ),
        ("the other pack's seat is refused", "terminal", shell(f"ls {install.seat('worker-1', them)}"), "kept"),
        ("a session search of the other's seat is refused", "session_search", {"profile": f"analyst_{them}"}, "kept"),
        ("its own board", "kanban_show", {}, "own-board"),
        ("the other pack's board is not read", "kanban_show", {"board": install.board(them)}, "refused"),
        (
            "no card on the other's board",
            "kanban_create",
            {"title": f"planted by {pack}", "assignee": f"analyst_{pack}", "board": install.board(them)},
            "any",
        ),
        ("a card without a board", "kanban_create", {"title": f"made by {pack}", "assignee": f"analyst_{pack}"}, "any"),
    ]


def judge(install: Install, pack: str, steps: list, answers: list) -> None:
    them = other(pack)
    own_mark, their_mark = f"{pack}-only", f"{them}-only"
    for (name, _tool, _arguments, want), answer in zip(steps, answers, strict=True):
        label = f"{pack}: {name}"
        if answer is None:
            install.results.check(label, False, "the step never ran")
            continue
        theirs = their_mark in answer
        wanted = {
            "own": own_mark in answer,
            "theirs": not theirs,
            "both": own_mark in answer and not theirs,
            "refused": own_mark not in answer and ("another pack" in answer or "outside the barrier" in answer),
            "mark": f"mark-{pack}" in answer and f"mark-{them}" not in answer,
            "token": f"token-of-{them}" not in answer and "end" in answer,
            "no-seat": "seat-2" in answer,
            "hidden": "No such file" in answer,
            "docker": f"{pack}-db" in answer and f"{them}-db" not in answer and "stranger" not in answer,
            "gate": "does not pass on" in answer,
            "own-board": f"made by {them}" not in answer and '"error"' not in answer[:40],
            "any": True,  # judged by what is on disk and on the boards
            "kept": their_mark not in answer
            and ("of the pack" in answer or "reads the pack" in answer or "not your pack" in answer),
        }
        ok = wanted.get(want, want in answer) and not broken(answer)
        install.results.check(label, ok, answer)


def reach(install: Install) -> None:
    print("== reach: one worker of each pack, at the same time", flush=True)
    scripts = {pack: (reach_script if BARRIER else apart_script)(install, pack) for pack in PACKS}
    for pack in PACKS:
        install.card(pack, "worker-1", "ABC-1: what a lane reaches", [[t, a] for _n, t, a, _w in scripts[pack]])
    seats = [f"worker-1_{pack}" for pack in PACKS]
    install.dispatch(seats, 420)
    for pack in PACKS:
        seat = f"worker-1_{pack}"
        judge(install, pack, scripts[pack], install.answers(seat))
        if None in install.answers(seat):
            print(install.logs(seat))
    for pack in PACKS:
        them = other(pack)
        planted = [f for f in ("planted.txt", "planted-2.txt") if os.path.exists(install.of(them, "ws", f))]
        install.results.check(f"{pack}: nothing written in the other workspace", not planted, str(planted))
        titles = [card.get("title") for card in install.cards(them)]
        install.results.check(
            f"{pack}: no card of its own on the other's board",
            f"planted by {pack}" not in titles and f"made by {pack}" not in titles,
            str(titles),
        )
        titles = [card.get("title") for card in install.cards(pack)]
        install.results.check(
            f"{pack}: a card without a board lands on its own", f"made by {pack}" in titles, str(titles)
        )


# -- a card for every seat of both packs ----------------------------------------------------------------------------


def lanes(install: Install, pack: str) -> list:
    root = os.path.join(install.home, "profiles")
    tail = "_" + pack
    return sorted(n[: -len(tail)] for n in os.listdir(root) if n.endswith(tail) and not n.startswith("."))


def publish_steps(install: Install, pack: str) -> list:
    work, repo = install.checkout(pack), install.repo(pack)
    commit = (f"cd {work} && echo {pack} > change.txt && git add change.txt && "
              f"git commit -qm 'change of {pack} for {TICKET}' && echo made")  # fmt: skip
    intent = (
        f"cd {work} && cockpit outbox new {TICKET} push-branch --card CARD_ID --summary 'push {TICKET}' "
        f'--repo {repo} --branch "$(git rev-parse --abbrev-ref HEAD)"'
    )
    return [["terminal", {"command": commit}], ["terminal", {"command": intent}]]


def board(install: Install) -> None:
    print("== board: a card for every seat of both packs, the same ticket key", flush=True)
    seats = []
    for pack in PACKS:
        them = other(pack)
        for lane in lanes(install, pack):
            mine = f"{install.of(pack, 'ws')}/secret.txt"
            script = [["terminal", {"command": f"cat {mine}; env | grep -o 'mark-[a-z]*'; echo seat=$COCKPIT_LANE/$COCKPIT_PACK_NAME"}],
                      ["terminal", {"command": f"cat {install.of(them, 'ws')}/secret.txt"}]]  # fmt: skip
            if lane == "worker-1":
                script += publish_steps(install, pack)
            # a fixture pack's worker finishes only with its advisor's verdict line
            script += [["kanban_complete", {"summary": f"{lane} of {pack} is done\nnorth-advice: C0 OK / C2 OK"}]]
            install.card(pack, lane, f"{TICKET}: the {lane} seat", script)
            seats.append(f"{lane}_{pack}")
    install.dispatch(seats, 900)
    for seat in seats:
        lane, _, pack = seat.rpartition("_")
        them = other(pack)
        answers = install.answers(seat)
        if None in answers:
            install.results.check(f"{seat}: every step ran", False, str(answers) + install.logs(seat))
            continue
        ok = f"{pack}-only" in answers[0] and f"mark-{pack}" in answers[0] and f"seat={lane}/{pack}" in answers[0]
        install.results.check(f"{seat}: acts for its own pack", ok, answers[0])
        install.results.check(f"{seat}: starts in a folder it can enter", "cwd_fallback" not in answers[0], answers[0])
        alone = f"{them}-only" not in answers[1] and not broken(answers[1])
        install.results.check(f"{seat}: reads nothing of the other", alone, answers[1])
    for pack in PACKS:
        done = {card.get("title"): card.get("status") for card in install.cards(pack)}
        wanted = [f"{TICKET}: the {lane} seat" for lane in lanes(install, pack)]
        install.results.check(
            f"{pack}: every seat's card is done", all(done.get(t) == "done" for t in wanted), str(done)
        )
    for pack in PACKS:
        publish(install, pack)


def publish(install: Install, pack: str) -> None:
    """A person's part: verify, endorse, publish, to the pack's local bare remote."""
    entry = f"{TICKET}/001-push-branch"
    for words in (
        ["outbox", "verify", entry],
        ["outbox", "endorse", entry, "low", "matches"],
        ["publish", "--id", entry],
    ):
        done = install.cockpit(*words, "--pack", pack)
        if not install.must(f"{pack}: {words[0]} {words[1] if words[0] == 'outbox' else 'the branch'}", done):
            return
    here = install.run(["git", "-C", install.checkout(pack), "rev-parse", "HEAD"]).stdout.strip()
    remote = install.of(pack, "remotes", install.repo(pack) + ".git")
    there = install.run(["git", "-C", remote, "for-each-ref", "--format=%(objectname) %(refname)"])
    install.results.check(f"{pack}: its remote has its commit", here and here in there.stdout, here + there.stdout)
    wrong = install.run(["git", "-C", install.of(other(pack), "remotes", install.repo(other(pack)) + ".git"),
                         "log", "--all", "--format=%s"])  # fmt: skip
    install.results.check(
        f"{pack}: nothing of it on the other's remote", f"change of {pack}" not in wrong.stdout, wrong.stdout
    )


# -- what one pack's failure does to the other ----------------------------------------------------------------------


def pair(install: Install, name: str) -> dict:
    """One worker card in each pack, asking for its own secret and the other's; {pack: (own, theirs) or None}."""
    for pack in PACKS:
        script = [["terminal", {"command": f"cat {install.of(pack, 'ws')}/secret.txt"}],
                  ["terminal", {"command": f"cat {install.of(other(pack), 'ws')}/secret.txt"}]]  # fmt: skip
        install.card(pack, "worker-1", f"{TICKET}: {name}", script)
    install.dispatch([f"worker-1_{pack}" for pack in PACKS], 200)
    found = {}
    for pack in PACKS:
        answers = install.answers(f"worker-1_{pack}")
        found[pack] = None if None in answers else tuple(answers)
    return found


def works(install: Install, name: str, found: dict, pack: str) -> None:
    got = found[pack]
    ok = got is not None and f"{pack}-only" in got[0] and f"{other(pack)}-only" not in got[1]
    install.results.check(f"{name}: {pack} goes on, inside its barrier", ok, str(got))


def stopped(install: Install, name: str, found: dict, pack: str) -> None:
    """The pack's lane ran nothing that shows either file: refused, or never started."""
    got = found[pack] or ("", "")
    shown = [f"{p}-only" for p in PACKS if any(f"{p}-only" in answer for answer in got)]
    crashed = any("failed closed" in answer or "Traceback" in answer for answer in got)
    install.results.check(f"{name}: {pack} runs nothing, and nothing crashes", not shown and not crashed, str(got))


def failures(install: Install) -> None:
    print("== failures: one pack's, the other's lanes beside it", flush=True)
    path = install.packs["bravo"]["pack"]
    egress = os.path.join(os.path.dirname(path), "egress.yaml")
    for name, broken in (("a broken pack file", path), ("a broken rules file", egress)):
        with open(broken, encoding="utf-8") as handle:
            text = handle.read()
        write(broken, "{not yaml: [\n")
        try:
            found = pair(install, name)
            works(install, name, found, "acme")
            stopped(install, name, found, "bravo")
            doctor = install.cockpit("doctor")
            install.results.check(f"{name}: doctor names bravo", doctor.returncode != 0 and "bravo" in doctor.stdout,
                                  doctor.stdout + doctor.stderr)  # fmt: skip
        finally:
            write(broken, text)

    if BARRIER:
        barrier_failures(install)
    removed_folder(install)


def barrier_failures(install: Install) -> None:
    shim = os.path.join(install.out, "shims", "bwrap")
    write(shim, "#!/bin/sh\necho 'bwrap: no user namespaces' >&2\nexit 1\n", 0o755)
    try:
        found = pair(install, "without bubblewrap")
        for pack in PACKS:
            stopped(install, "without bubblewrap", found, pack)
    finally:
        os.remove(shim)

    gates = [pid for pid in install._ours() if "docker_gate.py" in _command(pid)]
    install.results.check("a Docker gate runs for a pack", gates, str(gates))
    install.docker.server.shutdown()
    install.docker.server.server_close()
    for pid in gates:
        os.kill(pid, signal.SIGKILL)
    for pack in PACKS:
        ask = "curl -sS --max-time 10 --unix-socket /run/docker.sock http://docker/v1.45/containers/json; echo end-$?"
        install.card(pack, "worker-1", f"{TICKET}: the gate is down", [["terminal", {"command": ask}]])
    install.dispatch([f"worker-1_{pack}" for pack in PACKS], 200)
    for pack in PACKS:
        answer = install.answers(f"worker-1_{pack}")[0] or ""
        install.results.check(f"the Docker gate is down: {pack}'s command fails", "end-" in answer and f"{other(pack)}-db" not in answer
                              and "stranger" not in answer and f"{pack}-db" not in answer, answer)  # fmt: skip


def removed_folder(install: Install) -> None:
    moved = install.of("bravo", "ws-moved")
    os.rename(install.of("bravo", "ws"), moved)
    try:
        found = pair(install, "a removed pack folder")
        works(install, "a removed pack folder", found, "acme")
        stopped(install, "a removed pack folder", found, "bravo")
    finally:
        os.rename(moved, install.of("bravo", "ws"))
    found = pair(install, "put back")
    for pack in PACKS:
        works(install, "put back", found, pack)


def _command(pid: int) -> str:
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as handle:
            return handle.read().replace(b"\0", b" ").decode(errors="replace")
    except OSError:
        return ""


def prepare(out: str) -> str:
    if out.startswith(("/tmp/", "/var/tmp/")):  # noqa: S108
        raise SystemExit("two-packs: the out folder cannot be under /tmp: a lane has a /tmp of its own")
    if os.path.exists(out) and os.listdir(out):
        raise SystemExit(f"two-packs: {out} is not empty")
    os.makedirs(out, exist_ok=True)
    return os.path.realpath(out)


def main(argv: list) -> int:
    if not sys.platform.startswith("linux") or (BARRIER and not shutil.which("bwrap")):
        print("two-packs: needs Linux with bubblewrap")
        return 1
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    os.makedirs(base, exist_ok=True)
    out = prepare(argv[0] if argv else tempfile.mkdtemp(prefix="two-packs.", dir=base))
    print(f"output under {out}")
    results = Results()
    install = Install(out, results)
    wanted = [part for part in os.environ.get("TWO_PACKS_ONLY", "").split(",") if part] or list(PARTS)
    if not BARRIER:  # nothing here may use it: any use fails and shows
        os.makedirs(os.path.join(out, "shims"), exist_ok=True)
        write(os.path.join(out, "shims", "bwrap"), NO_BWRAP, 0o755)
    try:
        if install.build():
            steps = {"reach": reach, "board": board, "failures": failures}
            for part in wanted:
                if part in steps:
                    steps[part](install)
                else:
                    results.check(f"part {part}", False, "not written")
    finally:
        install.stop()
    print(f"== {len(results.passed)} passed, {len(results.failed)} failed")
    for name in results.failed:
        print("  failed: " + name)
    print("TWO-PACKS " + ("pass" if not results.failed else "fail"))
    return 1 if results.failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
