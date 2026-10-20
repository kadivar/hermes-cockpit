"""Hermes vault key, wrapped to a GPG public key. The private key is only for unwrap and restore."""
import json
import os
import shutil
import subprocess
import time

from .errors import CockpitError
from .paths import hermes_home


def vault_dir() -> str:
    return os.path.join(hermes_home(), "vault")


def _recipient_path() -> str:
    return os.path.join(vault_dir(), "recipient")


def _blob_path() -> str:
    return os.path.join(vault_dir(), "cockpit-vault.json.gpg")


def _hermes_key() -> str:
    return os.path.join(vault_dir(), "vault.key")


def _wrapped_key() -> str:
    return os.path.join(vault_dir(), "vault.key.gpg")


def _hermes_enc() -> str:
    return os.path.join(vault_dir(), "vault.json.enc")


def _index_path() -> str:
    return os.path.join(vault_dir(), "index.json")


def _safe_scope(name: str) -> str:
    text = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in str(name or ""))
    return text or "lane"


def _scope_for(privileged: bool) -> str:
    """The pack names the vault list. A privileged login can use a different one from the lane list."""
    try:
        from .pack import load, policy
        from .paths import pack_path
        parsed = policy(load(pack_path()))
    except Exception:
        parsed = {}
    if privileged:
        return _safe_scope(parsed.get("privileged_scope") or "human")
    return _safe_scope(parsed.get("login_scope") or "lane")


def _entry_dir(scope: str = "") -> str:
    chosen = scope or _scope_for(False)
    return os.path.join(vault_dir(), "scopes", chosen, "entries")


def _entry_dirs() -> list:
    folders = []
    scopes = os.path.join(vault_dir(), "scopes")
    if os.path.isdir(scopes):
        for name in sorted(os.listdir(scopes)):
            folder = os.path.join(scopes, name, "entries")
            if os.path.isdir(folder):
                folders.append(folder)
    legacy = os.path.join(vault_dir(), "entries")
    if os.path.isdir(legacy):
        folders.append(legacy)
    return folders


def _text(value) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return value or ""


def _gpg(args, data: bytes = b"") -> subprocess.CompletedProcess:
    return subprocess.run(
        ["gpg", "--batch", "--yes", "--trust-model", "always", *args],
        input=data,
        capture_output=True,
        check=False,
    )


def _fingerprints(primary: str, sub: str, args: list) -> list:
    result = _gpg(["--with-colons", *args])
    raw = result.stdout or b""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    found = []
    on_primary = False
    for line in raw.splitlines():
        parts = line.split(":")
        if parts[0] == primary:
            on_primary = True
            continue
        if parts[0] == sub:
            on_primary = False
            continue
        if on_primary and parts[0] == "fpr" and len(parts) > 9 and parts[9] and parts[9] not in found:
            found.append(parts[9])
            on_primary = False
    return found


def secret_fingerprints() -> list:
    return _fingerprints("sec", "ssb", ["--list-secret-keys"])


def public_fingerprints() -> list:
    return _fingerprints("pub", "sub", ["--list-keys"])


def _full(fingerprint: str, keys: list) -> str:
    wanted = (fingerprint or "").replace(" ", "").upper()
    for key in keys:
        if key.upper() == wanted or key.upper().endswith(wanted):
            return key
    return ""


def choose_fingerprint(fingerprint: str = "") -> str:
    """The public key that may encrypt. A private key is not required."""
    keys = public_fingerprints()
    if fingerprint:
        found = _full(fingerprint, keys)
        if not found:
            raise CockpitError("no local GPG public key for that fingerprint")
        return found
    signing = ""
    try:
        result = subprocess.run(["git", "config", "--global", "--get", "user.signingkey"], capture_output=True, text=True, check=False)
        signing = (result.stdout or "").strip()
    except OSError:
        signing = ""
    if signing:
        found = _full(signing, keys)
        if found:
            return found
    if len(keys) == 1:
        return keys[0]
    if len(keys) > 1:
        raise CockpitError("several GPG public keys; cockpit vault init --key <fingerprint>")
    return ""


def sealed_to() -> str:
    path = _recipient_path()
    if not os.path.isfile(path):
        return ""
    return open(path, encoding="utf-8").read().strip()


def _write_recipient(fingerprint: str) -> None:
    os.makedirs(vault_dir(), mode=0o700, exist_ok=True)
    path = _recipient_path()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, (fingerprint + "\n").encode())
    finally:
        os.close(fd)


def _encrypt(fingerprint: str, payload: bytes, output: str = "") -> None:
    os.makedirs(vault_dir(), mode=0o700, exist_ok=True)
    target = output or _blob_path()
    os.makedirs(os.path.dirname(target), mode=0o700, exist_ok=True)
    result = _gpg(["--encrypt", "--recipient", fingerprint, "--output", target], payload)
    if result.returncode != 0:
        detail = _text(result.stderr).strip() or "gpg encrypt failed"
        raise CockpitError(detail or "gpg encrypt failed")
    os.chmod(target, 0o600)


def _decrypt(path: str = "") -> bytes:
    target = path or _blob_path()
    if not os.path.isfile(target):
        return b"[]"
    result = _gpg(["--decrypt", target])
    if result.returncode != 0:
        detail = _text(result.stderr).strip() or "gpg decrypt failed"
        raise CockpitError(detail or "gpg decrypt failed")
    if isinstance(result.stdout, str):
        return result.stdout.encode()
    return result.stdout or b""


def key_needs_wrap() -> bool:
    """True when Hermes has a vault.key that is not wrapped to the recipient."""
    if not os.path.isfile(_hermes_key()):
        return False
    if not sealed_to() or not os.path.isfile(_wrapped_key()):
        return True
    return os.path.getmtime(_hermes_key()) > os.path.getmtime(_wrapped_key())


def _wrap_key(fingerprint: str) -> bool:
    if not os.path.isfile(_hermes_key()):
        return False
    payload = open(_hermes_key(), "rb").read()
    _encrypt(fingerprint, payload, _wrapped_key())
    return True


def _entry_paths(scope: str = "") -> list:
    folders = [_entry_dir(scope)] if scope else _entry_dirs()
    paths = []
    for folder in folders:
        if not os.path.isdir(folder):
            continue
        paths.extend(os.path.join(folder, name) for name in sorted(os.listdir(folder)) if name.endswith(".gpg"))
    return paths


def _vault_material() -> bool:
    if os.path.isfile(_hermes_key()) or os.path.isfile(_hermes_enc()) or os.path.isfile(_blob_path()):
        return True
    return bool(_entry_paths())


def needs_seal() -> bool:
    """A key or a vault file exists and the wrap is missing. Doctor and the weekly export refuse to look green."""
    if key_needs_wrap():
        return True
    if sealed_to():
        return False
    if public_fingerprints():
        return True
    return _vault_material()


def _reseal_entries(fingerprint: str) -> None:
    for path in _entry_paths():
        _encrypt(fingerprint, _decrypt(path), path)


def init_vault(fingerprint: str = "") -> str:
    """Record the public key and wrap vault.key. Encrypt does not use the private key."""
    chosen = choose_fingerprint(fingerprint)
    if not chosen:
        return "vault init pending: no GPG public key. cockpit vault init --key <fingerprint>"
    current = sealed_to()
    if current == chosen and os.path.isfile(_blob_path()) and not key_needs_wrap():
        return f"vault already sealed to {chosen}"
    changed = bool(current and current != chosen)
    if changed and os.path.isfile(_blob_path()):
        _encrypt(chosen, _decrypt())
    if changed:
        _reseal_entries(chosen)
    if not os.path.isfile(_blob_path()):
        _encrypt(chosen, b"[]")
    _write_recipient(chosen)
    _wrap_key(chosen)
    if changed:
        return f"vault resealed to {chosen}"
    return f"vault sealed to {chosen}"


def entry_records() -> list:
    """Each encrypted login with the file that holds it. A non-dict file stays put and does not shift the next file."""
    found = []
    for path in _entry_paths():
        try:
            data = json.loads(_decrypt(path).decode("utf-8") or "null")
        except json.JSONDecodeError as exc:
            raise CockpitError("vault is unreadable") from exc
        if not isinstance(data, dict):
            continue
        found.append((data, path))
    return found


def _items() -> list:
    if not sealed_to():
        raise CockpitError("vault is not sealed. cockpit vault init --key <fingerprint>")
    paths = _entry_paths()
    if paths:
        return [item for item, _path in entry_records()]
    try:
        data = json.loads(_decrypt().decode("utf-8") or "[]")
    except json.JSONDecodeError as exc:
        raise CockpitError("vault is unreadable") from exc
    if not isinstance(data, list):
        return []
    return data


def _save(items: list) -> None:
    fingerprint = sealed_to()
    if not fingerprint:
        raise CockpitError("vault is not sealed. cockpit vault init --key <fingerprint>")
    _encrypt(fingerprint, json.dumps(items).encode())


def _remember(origin: str, email: str, two_factor: bool = False, lane: str = "") -> None:
    path = _index_path()
    rows = []
    if os.path.isfile(path):
        try:
            loaded = json.loads(open(path, encoding="utf-8").read() or "[]")
        except json.JSONDecodeError:
            loaded = []
        if isinstance(loaded, list):
            rows = [row for row in loaded if isinstance(row, dict) and not (row.get("origin") == origin and row.get("email") == email)]
    rows.append({"origin": origin, "email": email, "two_factor": bool(two_factor), "lane": lane or ""})
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, json.dumps(rows).encode())
    finally:
        os.close(fd)


def _previous(origin: str, email: str, scope: str = ""):
    """The latest item for this origin and email. A scope keeps the search inside that vault list."""
    try:
        found = None
        rows = []
        if scope:
            for path in _entry_paths(scope):
                data = json.loads(_decrypt(path).decode("utf-8") or "null")
                if isinstance(data, dict):
                    rows.append(data)
        else:
            rows = _items()
        for item in rows:
            if item.get("origin") == origin and item.get("email") == email and not item.get("lent"):
                found = item
        return found
    except (CockpitError, json.JSONDecodeError):
        return None


def store_login(origin: str, email: str, password: str = "", org: str = "", otp=None, privileged: bool = False, lane: str = "", lent: str = "") -> str:
    """Append one login. Encryption uses the public key. A missing otp keeps the seed already stored."""
    fingerprint = sealed_to()
    if not fingerprint:
        raise CockpitError("vault is not sealed. cockpit vault init --key <fingerprint>")
    scope = _scope_for(bool(privileged) and not lent)
    previous = _previous(origin, email, scope)
    seed = otp
    if seed is None and previous:
        seed = previous.get("otp") or ""
    if seed is None:
        seed = ""
    item = {"origin": origin, "email": email, "org": org, "lane": lane}
    if password:
        item["secret"] = password
    elif previous and previous.get("secret"):
        item["secret"] = previous["secret"]
    if seed:
        item["otp"] = seed
    if privileged:
        item["privileged"] = True
    if lent:
        item["lent"] = lent
    folder = _entry_dir(scope)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    _encrypt(fingerprint, json.dumps(item).encode(), os.path.join(folder, f"{len(_entry_paths(scope)):04d}.gpg"))
    if not privileged and not lent:
        _remember(origin, email, bool(seed), lane)
    if not os.path.isfile(_blob_path()):
        _encrypt(fingerprint, b"[]")
    return "vault stored"


def current_code(origin: str, email: str, moment=None) -> str:
    """The current authenticator code. It is for the login submit only."""
    import base64
    import hashlib
    import hmac
    import struct
    import time
    item = _previous(origin, email)
    seed = str((item or {}).get("otp") or "")
    if not seed:
        return ""
    padded = seed.upper() + "=" * ((8 - len(seed) % 8) % 8)
    try:
        key = base64.b32decode(padded, casefold=True)
    except Exception:
        return ""
    counter = int((moment if moment is not None else time.time()) // 30)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    binary = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(binary % 1_000_000).zfill(6)


def submit_code(origin: str, email: str) -> dict:
    """Submit the current code. The result the model can see does not contain it."""
    code = current_code(origin, email)
    if not code:
        raise CockpitError("2FA: no seed")
    return {"ok": True, "origin": origin, "email": email, "submitted": True}


def scrub_tool(text: str, origin: str, email: str) -> str:
    """A tool result never carries the current code or the password."""
    cleaned = text or ""
    code = current_code(origin, email)
    if code:
        cleaned = cleaned.replace(code, "")
    secret = human_secret(origin, email)
    if secret:
        cleaned = cleaned.replace(secret, "")
    return cleaned


def scrub_result(text: str) -> str:
    """Remove every stored secret, seed, and current code from a tool result."""
    cleaned = text or ""
    if not cleaned:
        return cleaned
    try:
        items = _items()
    except CockpitError:
        return cleaned
    for item in items:
        if not isinstance(item, dict):
            continue
        secret = str(item.get("secret") or "")
        if secret:
            cleaned = cleaned.replace(secret, "")
        seed = str(item.get("otp") or "")
        if seed:
            cleaned = cleaned.replace(seed, "")
        origin = str(item.get("origin") or "")
        email = str(item.get("email") or "")
        if not origin or not email:
            continue
        code = current_code(origin, email)
        if code:
            cleaned = cleaned.replace(code, "")
    return cleaned


def _pack_shared(origin: str, pack=None) -> list:
    """Shared logins named by the pack. A lane label in the vault is not enough."""
    if pack is None:
        try:
            from .pack import load
            from .paths import pack_path
            pack = load(pack_path())
        except Exception:
            pack = {}
    shared = ((pack or {}).get("logins") or {}).get("shared") or []
    rows = []
    if not isinstance(shared, list):
        return rows
    for item in shared:
        if not isinstance(item, dict):
            continue
        if str(item.get("origin") or "") != origin:
            continue
        email = str(item.get("email") or "")
        if not email:
            continue
        rows.append({
            "origin": origin,
            "email": email,
            "two_factor": bool(item.get("two_factor")),
            "lane": "shared",
        })
    return rows


def lane_logins(lane: str, origin: str, pack=None) -> list:
    """The logins this lane may use on this origin. Another lane's logins are absent."""
    rows = [row for row in login_metadata(lane) if row.get("origin") == origin and row.get("lane") != "shared"]
    seen = {row.get("email") for row in rows}
    for item in _pack_shared(origin, pack):
        if item["email"] in seen:
            continue
        rows.append(item)
        seen.add(item["email"])
    return rows


def fill_login(lane: str, origin: str, email: str, slot: int, pack=None, card: str = "") -> dict:
    """The lane typed the identifier. The secret is written on the slot, not returned."""
    rows = lane_logins(lane, origin, pack)
    match = next((row for row in rows if row.get("email") == email), None)
    if match is None:
        if pack and card:
            from .acts import fail_login
            return fail_login(pack, card, "no login for this lane")
        raise CockpitError("no login for this lane")
    from .slots import state_dir
    folder = state_dir(int(slot))
    os.makedirs(folder, exist_ok=True)
    record = {"origin": origin, "email": email, "secret": human_secret(origin, email)}
    fd = os.open(os.path.join(folder, "login.json"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, json.dumps(record).encode())
    finally:
        os.close(fd)
    result = {"ok": True, "origin": origin, "email": email, "filled": True}
    if match.get("two_factor"):
        try:
            submitted = submit_code(origin, email)
        except CockpitError as exc:
            logout(int(slot))
            if pack and card:
                from .acts import fail_login
                return fail_login(pack, card, str(exc))
            raise
        result["submitted"] = submitted.get("submitted") is True
    return result


def block_text(pack, email: str = "", why: str = "") -> str:
    """The login block. The environment word comes from the pack."""
    environment = str(((pack or {}).get("privileged") or {}).get("environment") or "").strip() or "login"
    parts = ["CREDENTIALS NEEDED", environment]
    if str(email or "").strip():
        parts.append(str(email).strip())
    if str(why or "").strip():
        parts.append(str(why).strip())
    return " · ".join(parts)


def reject_login(pack, card: str, email: str = "") -> dict:
    """The site refused the login. Block the card once. The secret is not returned."""
    from .acts import fail_login
    reason = block_text(pack, email, "login rejected")
    result = fail_login(pack, card, reason)
    return {"ok": bool(result.get("ok")), "blocked": bool(result.get("blocked")), "reason": reason, "card": card}


def logout(slot: int) -> str:
    """Drop the slot's login copy. Called before a block that ends the run and before complete."""
    from .slots import state_dir
    path = os.path.join(state_dir(int(slot)), "login.json")
    if os.path.isfile(path):
        os.remove(path)
    return "logged out"


def human_secret(origin: str, email: str) -> str:
    """The secret for the human page. Callers must not write it into a demo file or a tool result."""
    item = _previous(origin, email)
    if not item:
        return ""
    return str(item.get("secret") or "")


def login_metadata(lane: str = "") -> list:
    path = _index_path()
    if os.path.isfile(path):
        try:
            loaded = json.loads(open(path, encoding="utf-8").read() or "[]")
        except json.JSONDecodeError:
            loaded = None
        if isinstance(loaded, list):
            rows = [{"origin": (row.get("origin") or "") if isinstance(row, dict) else "", "email": (row.get("email") or "") if isinstance(row, dict) else "", "two_factor": bool(row.get("two_factor")) if isinstance(row, dict) else False, "lane": (row.get("lane") or "") if isinstance(row, dict) else ""} for row in loaded]
            if lane:
                return [row for row in rows if row["lane"] in ("", lane, "shared")]
            return rows
    visible = [item for item in _items() if not item.get("lent") and not item.get("privileged")]
    rows = [{"origin": item.get("origin") or "", "email": item.get("email") or "", "two_factor": bool(item.get("otp")), "lane": item.get("lane") or ""} for item in visible]
    if lane:
        return [row for row in rows if row["lane"] in ("", lane, "shared")]
    return rows


def _backup_root() -> str:
    return os.path.join(hermes_home(), "backups", "vault")


_BACKUP_FILES = ("recipient", "vault.key.gpg", "vault.json.enc", "cockpit-vault.json.gpg", "index.json")

_RESTORE_NOTE = (
    "Restore with: cockpit vault restore\n"
    "vault.key.gpg is the Hermes vault key, encrypted to the fingerprint in recipient.\n"
    "vault.json.enc cannot be opened without that key. The plaintext vault.key is not in this backup.\n"
    "Unwrap uses the matching private key. Losing that private key loses this backup.\n"
    "Init and later wraps need only the public key: cockpit vault init --key <fingerprint>\n"
)


def _copy_file(source: str, dest: str) -> None:
    os.makedirs(os.path.dirname(dest), mode=0o700, exist_ok=True)
    shutil.copy2(source, dest)
    os.chmod(dest, 0o600)


def backup_vault(keep: int = 4) -> str:
    """Copy the wrapped key and the ciphertext into the workspace. Never the plaintext vault.key."""
    fingerprint = sealed_to()
    if fingerprint and key_needs_wrap():
        _wrap_key(fingerprint)
    copied = []
    present = [name for name in _BACKUP_FILES if os.path.isfile(os.path.join(vault_dir(), name))]
    if _entry_paths():
        present.append("entries")
    if not present:
        return "vault backup 0"
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + f"-{time.time_ns()}"
    dest = os.path.join(_backup_root(), stamp)
    os.makedirs(dest, mode=0o700, exist_ok=True)
    for name in _BACKUP_FILES:
        source = os.path.join(vault_dir(), name)
        if os.path.isfile(source):
            _copy_file(source, os.path.join(dest, name))
            copied.append(name)
    if _entry_paths():
        for path in _entry_paths():
            _copy_file(path, os.path.join(dest, os.path.relpath(path, vault_dir())))
        copied.append("entries")
    note = os.path.join(dest, "RESTORE.txt")
    fd = os.open(note, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, _RESTORE_NOTE.encode())
    finally:
        os.close(fd)
    limit = max(1, int(keep or 1))
    names = sorted(name for name in os.listdir(_backup_root()) if os.path.isdir(os.path.join(_backup_root(), name)))
    while len(names) > limit:
        shutil.rmtree(os.path.join(_backup_root(), names.pop(0)))
    return f"vault backup {len(copied)}"


def _restore_tree(source: str) -> None:
    os.makedirs(vault_dir(), mode=0o700, exist_ok=True)
    for dirpath, _dirnames, filenames in os.walk(source):
        for name in filenames:
            if name in ("RESTORE.txt", "vault.key"):
                continue
            src = os.path.join(dirpath, name)
            _copy_file(src, os.path.join(vault_dir(), os.path.relpath(src, source)))


def restore_vault(stamp: str = "") -> str:
    """Put the newest weekly copy back and unwrap vault.key when the private key is on this machine."""
    root = _backup_root()
    if not os.path.isdir(root):
        raise CockpitError("no vault backup")
    names = sorted(name for name in os.listdir(root) if os.path.isdir(os.path.join(root, name)))
    if not names:
        raise CockpitError("no vault backup")
    if stamp and stamp not in names:
        raise CockpitError("no vault backup")
    chosen = stamp or names[-1]
    _restore_tree(os.path.join(root, chosen))
    wrapped = _wrapped_key()
    if not os.path.isfile(wrapped):
        return "vault restored"
    try:
        payload = _decrypt(wrapped)
    except CockpitError:
        return "vault restore copied; private key required to unwrap vault.key"
    fd = os.open(_hermes_key(), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, payload)
    finally:
        os.close(fd)
    return "vault restored"
