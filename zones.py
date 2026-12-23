#!/usr/bin/env python3
"""Which time zone Matt was in on each day.

lifelog works this out from the Trip Planner and flight times and serves it at
/api/day-zones: for each date, the zone he was in at 04:00 that morning.
RescueTime stamps phone time with the phone's own clock, and a "day" follows
the traveler, so both need it.

config.json:
    lifelog_url          e.g. https://lifelog.example.com
    lifelog_token_file   path to a file holding a read token

Without lifelog_url every day is `rescuetime_timezone` (or the caller's
default), which is right for someone who never changes zone.
"""

import datetime
import json
import logging
import os
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

import common

log = logging.getLogger(__name__)

CACHE_PATH = os.path.join(common.BASE_DIR, "day_zones.json")
CACHE_HOURS = 6
UTC = datetime.timezone.utc


class ZonesUnavailable(Exception):
    """lifelog did not answer and no earlier answer covers these days."""


def _date(d) -> datetime.date:
    return d if isinstance(d, datetime.date) else datetime.date.fromisoformat(d)


def configured(config: dict) -> bool:
    url = config.get("lifelog_url")
    return bool(url) and not str(url).startswith("<")


def _fetch(config: dict, first: datetime.date, last: datetime.date) -> dict:
    with open(os.path.expanduser(config["lifelog_token_file"])) as f:
        token = f.read().strip()
    url = (config["lifelog_url"].rstrip("/") + "/api/day-zones?"
           + urllib.parse.urlencode({"from": first.isoformat(), "to": last.isoformat()}))
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {token}", "User-Agent": common.KIMAI_USER_AGENT})
    with urllib.request.urlopen(req, timeout=8) as resp:
        got = json.loads(resp.read())["zones"]
    for name in set(got.values()):
        ZoneInfo(name)          # an unknown name raises here, not mid-send
    return got


_retry_after = None    # no new request to lifelog before this, after one failed


def _load_cache() -> dict:
    try:
        with open(CACHE_PATH) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_cache(cache: dict):
    tmp = f"{CACHE_PATH}.{os.getpid()}.tmp"
    with open(tmp, "w") as f:
        json.dump(cache, f, indent=1, sort_keys=True)
    os.replace(tmp, CACHE_PATH)


def day_zones(config: dict, first, last, default: str = None) -> dict:
    """{date_str: zone name} for every day from first to last, inclusive."""
    first, last = _date(first), _date(last)
    days = [(first + datetime.timedelta(days=i)).isoformat()
            for i in range((last - first).days + 1)]
    if not configured(config):
        zone = default or config.get("rescuetime_timezone") or common.kimai_timezone(config)
        return {d: zone for d in days}

    now = datetime.datetime.now(UTC)
    cache = _load_cache()
    known = cache.get("zones", {})
    covered = all(d in known for d in days)
    try:
        age = now - datetime.datetime.fromisoformat(cache["fetched_at"])
        fresh = datetime.timedelta(0) <= age < datetime.timedelta(hours=CACHE_HOURS)
    except (KeyError, ValueError):
        fresh = False
    if covered and fresh:
        return {d: known[d] for d in days}
    global _retry_after
    try:
        # Callers run inside the capture loop, which must not wait on every call.
        if _retry_after and now < _retry_after:
            raise OSError("no answer a moment ago")
        lo = min(first, now.date() - datetime.timedelta(days=30))
        hi = max(last, now.date() + datetime.timedelta(days=3))
        got = _fetch(config, lo, hi)
        _save_cache({"fetched_at": now.isoformat(), "zones": got})
        return {d: got[d] for d in days}
    except Exception as e:
        if not _retry_after or now >= _retry_after:
            _retry_after = now + datetime.timedelta(minutes=5)
        if covered:
            log.warning(f"lifelog time zones unavailable ({e}); using the last answer")
            return {d: known[d] for d in days}
        raise ZonesUnavailable(f"no time zone for {first} to {last}: {e}") from e


def system_zone() -> str:
    """The Mac's current zone name, or None when it can't be read."""
    path = os.path.realpath("/etc/localtime")
    return path.split("zoneinfo/", 1)[1] if "zoneinfo/" in path else None


def to_utc(clock: datetime.datetime, zone: str) -> datetime.datetime:
    """A naive local clock time as naive UTC, the way the logs store times."""
    return clock.replace(tzinfo=ZoneInfo(zone)).astimezone(UTC).replace(tzinfo=None)


def day_bounds_utc(config: dict, date_str: str, default: str = None) -> tuple:
    """Naive-UTC (start, end) of the local day. It ends where the next one
    starts, so days across a zone change neither overlap nor leave a gap."""
    day = _date(date_str)
    after = day + datetime.timedelta(days=1)
    z = day_zones(config, day, after, default)
    midnight = datetime.time.min
    return (to_utc(datetime.datetime.combine(day, midnight), z[day.isoformat()]),
            to_utc(datetime.datetime.combine(after, midnight), z[after.isoformat()]))


# On a day the zone changes, the phone's clock jumps somewhere in it. The jump
# is taken to sit in a quiet stretch at least this long: the phone is off or
# unused in the air.
MIN_SWITCH_GAP = datetime.timedelta(minutes=60)
# A longer jump east is an overnight flight: the clock doesn't change on the day
# it leaves, and on the day it lands the night is spent in the air.
MAX_SAME_DAY_EAST = datetime.timedelta(hours=4)
DAY_STARTS = datetime.time(4)   # day_zones gives the zone at this hour


def trips(config: dict) -> list:
    """The trips in `trips_file`, with the legs that have a start.
    Empty when none is set. Raises when the file can't be read: a wrong guess
    about a travel day would be kept."""
    path = config.get("trips_file")
    if not path or path.startswith("<"):
        return []

    try:
        with open(os.path.expanduser(path)) as f:
            found = json.load(f)["trips"]
        return [{**t, "legs": [leg for leg in t.get("legs") or [] if leg.get("start_date")]}
                for t in found if t.get("start_date") and t.get("end_date")]
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise ZonesUnavailable(f"trips file {path} unreadable: {type(e).__name__}: {e}") from e


def lands_on(config: dict, date_str: str) -> bool:
    """True when a stop starts or a trip ends on this day. A first stop dated
    from the day the trip begins says nothing: that is the day he leaves."""
    return any(t["start_date"] < date_str and (
        date_str == t["end_date"] or any(leg["start_date"] == date_str for leg in t["legs"]))
        for t in trips(config))


def place_clocks(clocks: list, zone: str, next_zone: str, landed: bool = False) -> dict:
    """{clock: naive UTC} for one day's phone clock times (naive datetimes).

    `zone` is where the day started and `next_zone` where the next one did.
    When they differ, the switch goes in the longest quiet stretch after 04:00
    that keeps the times in order. The whole day keeps `zone` when there is no
    such stretch, or on the day an overnight flight east leaves. `landed` says
    this is the day it lands instead: the stretch may then start at midnight."""
    clocks = sorted(set(clocks))
    before = {c: to_utc(c, zone) for c in clocks}
    if zone == next_zone:
        return before
    after = {c: to_utc(c, next_zone) for c in clocks}
    if not clocks:
        return before
    overnight = before[clocks[-1]] - after[clocks[-1]] > MAX_SAME_DAY_EAST
    if overnight and not landed:
        log.info(f"{clocks[0]:%Y-%m-%d} read as {zone} all day, as the day an overnight flight left. "
                 "The day one lands is known from trips_file alone")
        return before
    gaps = sorted(((b - a, a, b) for a, b in zip(clocks, clocks[1:])
                   if (overnight or a.time() >= DAY_STARTS) and b - a >= MIN_SWITCH_GAP),
                  key=lambda g: (-g[0], g[1]))
    if overnight:
        asleep = clocks[0] - datetime.datetime.combine(clocks[0].date(), datetime.time.min)
        if not gaps or asleep >= gaps[0][0]:
            return after
    for _gap, last, first in gaps:
        if after[first] > before[last]:
            return {c: before[c] if c <= last else after[c] for c in clocks}
    return before
