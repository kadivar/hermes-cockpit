# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Two rules stand for Hermes's detector: the names and shapes are Hermes's, the rules are not."""


def detect_dangerous_command(command: str) -> tuple:
    return (True, "recursive delete", "recursive delete") if "rm -rf" in command else (False, None, None)


def detect_remote_writes(command: str) -> list:
    return ["merge a pull request"] if "forge merge" in command else []


def _is_permanently_approved(pattern_key: str) -> bool:
    return False


def _command_matches_permanent_allowlist(command: str) -> bool:
    return False


def _should_skip_container_guards(env_type: str, has_host_access: bool = False) -> bool:
    return env_type == "docker" and not has_host_access
