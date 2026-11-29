# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
import hashlib
import hmac

from ....exceptions import InvalidTag

TAG = 16


class AESGCM:
    def __init__(self, key: bytes):
        self.key = key

    def _stream(self, nonce: bytes, data: bytes) -> bytes:
        blocks = (len(data) + 31) // 32
        pad = b"".join(hashlib.sha256(self.key + nonce + str(index).encode()).digest() for index in range(blocks))
        return bytes(a ^ b for a, b in zip(data, pad))

    def _tag(self, nonce: bytes, data: bytes, associated: bytes) -> bytes:
        return hmac.new(self.key, nonce + str(len(associated)).encode() + associated + data, hashlib.sha256).digest()[
            :TAG
        ]

    def encrypt(self, nonce: bytes, data: bytes, associated: bytes) -> bytes:
        hidden = self._stream(nonce, data)
        return hidden + self._tag(nonce, hidden, associated)

    def decrypt(self, nonce: bytes, data: bytes, associated: bytes) -> bytes:
        hidden, tag = data[:-TAG], data[-TAG:]
        if not hmac.compare_digest(tag, self._tag(nonce, hidden, associated)):
            raise InvalidTag()
        return self._stream(nonce, hidden)
