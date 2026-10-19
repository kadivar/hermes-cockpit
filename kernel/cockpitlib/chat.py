"""One terminal per ticket, held by this process. Closing the modal leaves it running."""
import base64
import os
import threading

from .paths import root, workspace, wt

_LOCK = threading.Lock()
_TERMS = {}


def chat_cwd(ticket: str) -> str:
    """own is the bound workspace. A ticket uses its worktree when one exists, otherwise the mounted repo root."""
    if ticket in ("", "own"):
        return workspace()
    folder = os.path.join(wt(), ticket)
    if os.path.isdir(folder):
        return folder
    return root()


def _clip(buf, base):
    if len(buf) <= 1_000_000:
        return buf, base
    cut = len(buf) - 600_000
    del buf[:cut]
    return buf, base + cut


def _coding_command() -> list:
    """The pack's coding command for a ticket session. Empty when the pack does not name one."""
    try:
        from .pack import load
        from .paths import pack_path
        pack = load(pack_path())
    except Exception:
        return []
    command = ((pack.get("providers") or {}).get("coding") or {}).get("command") or []
    if not isinstance(command, list) or not command:
        return []
    if not all(isinstance(part, str) and part for part in command):
        return []
    return list(command)


def _argv(ticket: str = "") -> list:
    custom = os.environ.get("COCKPIT_CHAT_ARGV") or ""
    if custom:
        return custom.split()
    if ticket not in ("", "own"):
        command = _coding_command()
        if command:
            return command
    shell = os.environ.get("SHELL") or "/bin/bash"
    if not os.path.isfile(shell):
        shell = "/bin/bash"
    return [shell, "-i"]


class Term:
    def __init__(self, argv, cwd, cols, rows):
        import fcntl
        import pty
        import struct
        import termios
        self.buf = bytearray()
        self.base = 0
        self.lock = threading.Lock()
        self.alive = True
        self.cwd = cwd
        self.argv = list(argv)
        pid, fd = pty.fork()
        if pid == 0:
            try:
                os.chdir(cwd)
                os.environ["TERM"] = "xterm-256color"
                os.execvp(argv[0], argv)
            except OSError as exc:
                os.write(2, str(exc).encode())
            os._exit(127)
        self.pid = pid
        self.fd = fd
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        while True:
            try:
                data = os.read(self.fd, 65536)
            except OSError:
                data = b""
            if not data:
                break
            with self.lock:
                self.buf += data
                self.buf, self.base = _clip(self.buf, self.base)
        self.alive = False
        try:
            os.waitpid(self.pid, 0)
        except ChildProcessError:
            pass

    def read(self, offset: int):
        with self.lock:
            end = self.base + len(self.buf)
            if offset < self.base:
                offset = self.base
            return bytes(self.buf[offset - self.base:]), end

    def write(self, data: bytes) -> None:
        if not self.alive:
            return
        os.write(self.fd, data)

    def resize(self, cols: int, rows: int) -> None:
        import fcntl
        import signal
        import struct
        import termios
        if not self.alive:
            return
        try:
            fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
            os.kill(self.pid, signal.SIGWINCH)
        except OSError:
            pass

    def kill(self) -> None:
        import signal
        try:
            os.kill(self.pid, signal.SIGTERM)
        except OSError:
            pass
        try:
            os.close(self.fd)
        except OSError:
            pass
        self.alive = False


def open_chat(ticket: str, cols: int = 120, rows: int = 36, reset: bool = False) -> dict:
    cwd = chat_cwd(ticket)
    with _LOCK:
        current = _TERMS.get(ticket)
        if reset and current is not None:
            current.kill()
            current = None
        if current is None or not current.alive:
            current = Term(_argv(ticket), cwd, cols, rows)
            _TERMS[ticket] = current
            attached = False
        else:
            current.resize(cols, rows)
            attached = True
    data, end = current.read(0)
    return {
        "ticket": ticket,
        "cwd": current.cwd,
        "alive": current.alive,
        "attached": attached,
        "offset": end,
        "replay": base64.b64encode(data).decode(),
        "text": data.decode("utf-8", "replace"),
    }


def read_chat(ticket: str, offset: int = 0) -> dict:
    with _LOCK:
        current = _TERMS.get(ticket)
    if current is None:
        return {"alive": False, "text": "", "data": "", "offset": offset, "gone": True}
    data, end = current.read(offset)
    return {
        "alive": current.alive,
        "text": data.decode("utf-8", "replace"),
        "data": base64.b64encode(data).decode(),
        "offset": end,
        "gone": False,
    }


def write_chat(ticket: str, payload: bytes) -> None:
    from .errors import CockpitError
    with _LOCK:
        current = _TERMS.get(ticket)
    if current is None or not current.alive:
        raise CockpitError("the chat is not running: open it again")
    current.write(payload)


def resize_chat(ticket: str, cols: int, rows: int) -> None:
    with _LOCK:
        current = _TERMS.get(ticket)
    if current is None:
        return
    current.resize(cols, rows)


def end_chat(ticket: str) -> None:
    with _LOCK:
        current = _TERMS.pop(ticket, None)
    if current is not None:
        current.kill()
