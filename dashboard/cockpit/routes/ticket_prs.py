# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A ticket's Find PRs (the pack's forge.find_ticket_prs): the open PRs of the forge's organisation that name the ticket,
and a watch record for each one the human picks. A local act of the human, like Forget on a PR: no intent, nothing
published, the forge only read. Without the key the read says it is off and asks nothing; the add is refused."""


def mount(router):
    from dashboard.cockpit.routes.pages import _act, _guard, _ticket

    @router.get("/ticket-prs")
    def ticket_prs(ticket: str, look: bool = False):
        """{ticket, enabled, prs}. The forge is asked only with look and the key on: the page asks enabled first to show
        its button, and looks when the human presses it."""
        pack = _guard()
        ticket = _ticket(pack, ticket)
        from cockpitlib.ticket_prs import enabled, find_ticket_prs

        on = enabled(pack)
        prs = _act(lambda: find_ticket_prs(pack, ticket)) if on and look else []
        return {"ticket": ticket, "enabled": on, "prs": prs}

    @router.post("/ticket-prs-add")
    def ticket_prs_add(body: dict):
        """A watch record for each PR picked ({ticket, prs: [{repo, number, url}]}) that has none; 409 with the key off."""
        pack = _guard()
        ticket = _ticket(pack, body.get("ticket"))
        from cockpitlib.ticket_prs import add_ticket_prs

        return _act(lambda: add_ticket_prs(pack, ticket, body.get("prs")))
