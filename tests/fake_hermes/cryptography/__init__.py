# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A stand-in for the four names hermes_bridge/seal.py takes from the cryptography package, for tests only, in the
standard library: the same call shapes and the same promises (a wrong key or a changed byte does not open), so tests
run without the package. It is no cipher to keep anything with. The real one is the one Hermes depends on."""
