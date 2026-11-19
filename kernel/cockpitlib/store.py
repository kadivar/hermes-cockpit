"""Atomic records and the receipt log: the one place a record is written.

A record is a plain file that crons, lanes, the routes and the human's CLI write and read at the same time. Every
writer here puts the bytes in a temp file beside the target, syncs it, and replaces the target in one step, so a
reader sees the old file or the new one and never half of either; reads take no lock.
"""
import errno
import itertools
import json
import os
import stat

from .paths import receipt_log

_COUNT = itertools.count()


def read_json(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _sync(fd) -> None:
    try:
        os.fsync(fd)
    except OSError as exc:   # a filesystem that cannot sync still gets the write: it worked there before
        if exc.errno not in (errno.EINVAL, errno.ENOTSUP):
            raise


def _temp(path: str, payload: bytes, mode) -> str:
    """A synced temp file beside the target holding the bytes: it has the target's mode, or for a new file the given
    one (as open() would create it when none is given)."""
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, exist_ok=True)
    try:
        kept = stat.S_IMODE(os.stat(path).st_mode)
    except OSError:
        kept = None
    if kept is not None and not os.access(path, os.W_OK):   # a file made read-only is not replaced behind its mode
        raise PermissionError(errno.EACCES, "the file is not writable", path)
    temp = os.path.join(folder, f".{os.path.basename(path)}.{os.getpid()}.{next(_COUNT)}.{os.urandom(3).hex()}.tmp")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666 if mode is None else mode)
    try:
        try:
            if kept is not None:
                os.fchmod(fd, kept)
            view = memoryview(payload)
            while view:
                view = view[os.write(fd, view):]
            _sync(fd)
        finally:
            os.close(fd)
    except BaseException:
        _drop(temp)
        raise
    return temp


def _drop(temp: str) -> None:
    try:
        os.unlink(temp)
    except OSError:
        pass


def write_bytes(path, payload: bytes, mode=None, exclusive: bool = False) -> None:
    """The file holds exactly these bytes, whole or not at all: an existing file keeps its mode, a link is written
    through, and missing parent folders are made. An exclusive write makes a new file or raises FileExistsError: of two
    writers of one name exactly one wins, and the file is whole from the moment it has its name."""
    path = os.fspath(path)
    if os.path.islink(path):
        path = os.path.realpath(path)
    temp = _temp(path, bytes(payload), mode)
    try:
        if exclusive:
            _link(temp, path)
        else:
            os.replace(temp, path)
    finally:
        _drop(temp)


def _link(temp: str, path: str) -> None:
    """The temp file gets the name only when nothing has it. Where the filesystem has no hard links the name is taken
    with an exclusive create first, and the bytes are moved onto it."""
    try:
        os.link(temp, path)
    except FileExistsError:
        raise
    except OSError:
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        os.replace(temp, path)


def write_text(path, text: str, encoding="utf-8", mode=None, exclusive: bool = False) -> None:
    """The file holds exactly this text, whole or not at all. An encoding of None is the one open() would use."""
    import locale
    write_bytes(path, text.encode(encoding or locale.getpreferredencoding(False)), mode, exclusive)


def dump_json(path, data, mode=None, exclusive: bool = False, **dumps) -> None:
    """The file holds exactly what json.dump(data, handle, **dumps) writes, whole or not at all."""
    write_bytes(path, json.dumps(data, **dumps).encode("utf-8"), mode, exclusive)


def write_json(path, data) -> bytes:
    """A record in the kernel's own form (two spaces, sorted keys, a final newline), whole or not at all. A new one is
    private to its owner, as it always was. The bytes written."""
    payload = (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8")
    write_bytes(path, payload, 0o600)
    return payload


def copy_file(source, path) -> None:
    """The file holds the bytes of the source, whole or not at all."""
    with open(source, "rb") as handle:
        write_bytes(path, handle.read())


def append_line(path, line: str, encoding="utf-8", mode=None) -> None:
    """The text is added to the end of the file in one write, so two writers never interleave inside a line. A missing
    final newline is added; the folder is made."""
    path = os.fspath(path)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    text = line if line.endswith("\n") else line + "\n"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o666 if mode is None else mode)
    try:
        os.write(fd, text.encode(encoding))
    finally:
        os.close(fd)


def log(line: str) -> None:
    append_line(receipt_log(), line.rstrip())
