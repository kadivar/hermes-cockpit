"""When a standup note starts. The pack sets the hour and the working days."""
import datetime


def pack_standup(pack) -> tuple:
    """The pack's standup hour and working days. A missing hour is not replaced."""
    from .errors import CockpitError
    hours = (pack or {}).get("hours") or {}
    hour = hours.get("standup")
    if hour is None:
        hour = (pack or {}).get("standup_hour")
    if hour is None:
        raise CockpitError("pack has no standup hour")
    days = (pack or {}).get("working_days")
    if not days:
        raise CockpitError("pack has no working days")
    return int(hour), tuple(int(day) for day in days)


def window_start(moment=None, *, hour: int, working=(0, 1, 2, 3, 4)) -> datetime.datetime:
    """The last working day's hour, on the local wall clock. Monday starts on Friday."""
    local = (moment or datetime.datetime.now()).astimezone()
    days = set(working)
    cursor = local.replace(hour=hour, minute=0, second=0, microsecond=0)
    while cursor.weekday() not in days or cursor > local:
        cursor = cursor - datetime.timedelta(days=1)
        cursor = cursor.replace(hour=hour, minute=0, second=0, microsecond=0)
    return cursor
