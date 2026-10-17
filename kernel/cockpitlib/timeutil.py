"""ISO timestamps and the quiet window state-commit uses."""
import datetime


def iso(now=None) -> str:
    moment = now or datetime.datetime.now(datetime.timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=datetime.timezone.utc)
    return moment.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def quiet(mtime: float, now: float, seconds: int = 300) -> bool:
    """True when nothing has been written inside the quiet window."""
    if mtime < 0:
        return False
    return (now - mtime) >= seconds
