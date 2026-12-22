# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A Kanban card's run: a single query nobody watches."""


def _is_single_query_approval_context() -> bool:
    return True
