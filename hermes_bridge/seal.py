# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Seal and open the files of a key-sealed vault, inside Hermes's environment (see cockpitlib.hermes_runtime).

The cipher is AES-256-GCM from the `cryptography` package that Hermes itself depends on (its vault store uses it), so
cockpit gains no dependency of its own. The 256 bit key is derived with HKDF-SHA256 from the bytes the caller gives,
whatever their encoding. A sealed file is MAGIC, a 12 byte nonce, then the ciphertext with its tag; MAGIC is
authenticated with it. The key and every value arrive and leave as base64 on stdin and stdout, never on a command
line, and an error names its kind only, never an input.

stdin: {"key": b64, "ops": [{"op": "seal" | "open", "data": b64}]}
stdout: {"results": [{"data": b64} | {"error": kind}]}, one per op, in order, or {"error": text} when nothing could run.
"""

import base64
import json
import os
import sys

MAGIC = b"cockpit-key-1\n"
INFO = b"cockpit vault file"
NONCE = 12


def cipher_for(material: bytes):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    return AESGCM(HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=INFO).derive(material))


def seal(cipher, data: bytes) -> bytes:
    nonce = os.urandom(NONCE)
    return MAGIC + nonce + cipher.encrypt(nonce, data, MAGIC)


def unseal(cipher, blob: bytes) -> bytes:
    if not blob.startswith(MAGIC):
        raise ValueError("not a sealed file")
    body = blob[len(MAGIC) :]
    return cipher.decrypt(body[:NONCE], body[NONCE:], MAGIC)


OPS = {"seal": seal, "open": unseal}


def answer(request: dict) -> dict:
    try:
        cipher = cipher_for(base64.b64decode(request["key"]))
    except ImportError:
        return {"error": "Hermes's Python has no cryptography package"}
    results = []
    for op in request.get("ops") or []:
        try:
            made = OPS[op["op"]](cipher, base64.b64decode(op["data"]))
            results.append({"data": base64.b64encode(made).decode()})
        except Exception as exc:  # noqa: BLE001 - one file that does not open is that file's answer, the batch goes on
            results.append({"error": type(exc).__name__})
    return {"results": results}


def main() -> int:
    print(json.dumps(answer(json.load(sys.stdin))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
