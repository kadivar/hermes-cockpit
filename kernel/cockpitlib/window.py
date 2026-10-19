"""When a standup note starts. The pack sets the hour and the working days."""
import datetime


def window_start(moment=None, hour: int = 11, working=(0, 1, 2, 3, 4)) -> datetime.datetime:
    """The last working day's hour, on the local wall clock. Monday starts on Friday."""
    local = (moment or datetime.datetime.now()).astimezone()
    days = set(working)
    cursor = local.replace(hour=hour, minute=0, second=0, microsecond=0)
    while cursor.weekday() not in days or cursor > local:
        cursor = cursor - datetime.timedelta(days=1)
        cursor = cursor.replace(hour=hour, minute=0, second=0, microsecond=0)
    return cursor
