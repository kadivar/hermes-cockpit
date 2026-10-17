"""Errors the CLI prints. exit_code is the process status."""


class CockpitError(Exception):
    exit_code = 1


class PackError(CockpitError):
    exit_code = 2


class NeedMigrate(CockpitError):
    exit_code = 2

    def __init__(self):
        super().__init__("load skill cockpit-migrate")


class Conflict(CockpitError):
    """The act is refused because the board or the slot is in another state."""

    exit_code = 409
