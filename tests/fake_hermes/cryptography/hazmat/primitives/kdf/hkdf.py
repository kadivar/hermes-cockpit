# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
import hashlib
import hmac


class HKDF:
    def __init__(self, algorithm, length, salt, info):
        self.length, self.salt, self.info = length, salt or b"\0" * algorithm.digest_size, info

    def derive(self, material: bytes) -> bytes:
        pseudo = hmac.new(self.salt, material, hashlib.sha256).digest()
        made, block, counter = b"", b"", 1
        while len(made) < self.length:
            block = hmac.new(pseudo, block + self.info + bytes([counter]), hashlib.sha256).digest()
            made, counter = made + block, counter + 1
        return made[: self.length]
