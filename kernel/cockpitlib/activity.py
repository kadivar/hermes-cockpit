"""Which board events count as the ticket moving, and which are housekeeping."""
HOUSEKEEPING = {"slot-assign", "unblock-login", "watcher", "sweep"}


def counts(kind: str) -> bool:
    return kind not in HOUSEKEEPING
