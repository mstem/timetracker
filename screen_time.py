#!/usr/bin/env python3
"""Screen time alerts and digital detox mode, sent to an ntfy topic.

launchd runs this every 30 minutes (com.terminaltracker.screen-time). Each run
fetches today's phone time from RescueTime, adds today's computer time from the
tracker's log, and sends at most:

    once a day   phone time passed its limit
    once a day   phone plus computer time passed its limit
    from 14:00   detox check-in: today so far against the last comparable day
    from 09:00   detox result: whether yesterday was a win, and the streak

Detox mode counts the phone plus computer time filed under personal projects,
so a busy workday is not a loss. A day is a win when that is less than the day
before, or under the floor. Days that change zone or place have no result.

    python3 screen_time.py              one run (what launchd calls)
    python3 screen_time.py --dry-run    print today's figures and any message, send nothing
    python3 screen_time.py --test       send one test message

Today's phone data is never written to logs/android/: a half day there would
be sent to Kimai as the whole day.
"""

import collections
import datetime
import fcntl
import json
import logging
import os
import sys
import urllib.request

import android_sync
import calendar_sync
import common
import tracker
import zones

log = logging.getLogger("screen_time")

STATE_PATH = os.path.join(common.BASE_DIR, "screen_time_state.json")
LOG_PATH = os.path.join(common.BASE_DIR, "screen_time.log")
UTC = datetime.timezone.utc

DEFAULTS = {
    "alerts_enabled": True,
    "detox_enabled": True,
    "phone_limit_minutes": 300,
    "total_limit_minutes": 480,
    "win_floor_minutes": 180,
    "rewards": [],
    "personal_customers": ["Life"],
    "ntfy_topic": "screen-time",
}
WINS_PER_REWARD = 3
QUIET_BEFORE, QUIET_FROM = 9, 21            # local hours: nothing outside 09:00 to 21:00
CHECKIN_FROM, CHECKIN_ANYWAY, CHECKIN_UNTIL = 14, 16, 18
STALE = datetime.timedelta(hours=1)
CURRENT_MAX_AGE = datetime.timedelta(minutes=5)
LOOKBACK_DAYS = 13                          # RescueTime keeps two weeks
# Needed to get around on a trip, so detox mode leaves them out there.
TRAVEL_CATEGORIES = {"Maps & Regional", "Travel & Outdoors"}
HOME_SCREEN = "Android home screen"


def settings(config: dict) -> dict:
    return {**DEFAULTS, **(config.get("screen_time") or {})}


def day_str(d: datetime.date) -> str:
    return d.isoformat()


def shift(date_str: str, days: int) -> str:
    return (datetime.date.fromisoformat(date_str) + datetime.timedelta(days=days)).isoformat()


def hm(minutes: float) -> str:
    m = int(round(minutes))
    if m < 60:
        return f"{m}m"
    return f"{m // 60}h{m % 60:02d}" if m % 60 else f"{m // 60}h"


# ---------------------------------------------------------------------------
# Measuring
# ---------------------------------------------------------------------------

def cut_at(entries: list, end: datetime.datetime, begin=datetime.datetime.min) -> list:
    """The part of each entry between `begin` and `end` (naive UTC)."""
    out = []
    for e in entries:
        start = max(common.parse_z(e["start"]), begin)
        stop = min(common.parse_z(e["end"]), end)
        if stop > start:
            out.append({**e, "start": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "end": stop.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "seconds": int((stop - start).total_seconds())})
    return out


def minutes(entries: list) -> float:
    return sum(e["seconds"] for e in entries) / 60


def current_session(now: datetime.datetime) -> list:
    """The computer session in progress, which the day's log doesn't have yet."""
    try:
        with open(tracker.CURRENT_FILE) as f:
            e = json.load(f)
        if now - common.parse_z(e["end"]) <= CURRENT_MAX_AGE:
            return [e]
    except (OSError, ValueError, KeyError):
        pass
    return []


class Day:
    """One day's phone and computer entries."""

    def __init__(self, date: str, phone: list, computer: list):
        self.date, self.phone, self.computer = date, phone, computer

    @property
    def phone_until(self):
        return max((common.parse_z(e["end"]) for e in self.phone), default=None)

    def until(self, end: datetime.datetime) -> "Day":
        return Day(self.date, cut_at(self.phone, end), cut_at(self.computer, end))

    def phone_minutes(self) -> float:
        return minutes(self.phone)

    def computer_minutes(self) -> float:
        return minutes(self.computer)

    def total_minutes(self) -> float:
        """Phone and computer, counting time on both once."""
        apart = tracker.subtract_intervals(self.phone, tracker.entry_intervals(self.computer))
        return minutes(self.computer) + minutes(apart)

    def top_app(self, skip_categories=frozenset()) -> tuple:
        by_app = collections.Counter()
        for e in self.phone:
            if e["app"] != HOME_SCREEN and e.get("category") not in skip_categories:
                by_app[e["app"]] += e["seconds"] / 60
        return by_app.most_common(1)[0] if by_app else (None, 0)


class PhoneUnavailable(Exception):
    """Phone time could not be read. `day` has the computer time alone."""

    def __init__(self, day: Day, why: Exception):
        super().__init__(f"no phone time for {day.date}: {type(why).__name__}: {why}")
        self.day = day


def fetch_day(config: dict, date: str, now: datetime.datetime) -> Day:
    phone, why = [], None
    try:
        phone = android_sync.rows_to_entries(android_sync.fetch_rows(config, date), config)
    except Exception as e:
        why = e
    # A session running over midnight is logged whole under the day it ended,
    # and the Mac dates its logs by its own zone. Read the logs either side
    # too and keep this day's share.
    computer = []
    for d in (shift(date, -1), date, shift(date, 1)):
        computer += tracker.load_entries(os.path.join(common.LOGS_DIR, f"{d}.json"))
    if date == day_str(datetime.date.today()):
        # A session that has just ended can be in both; the log's copy wins.
        starts = {e["start"] for e in computer}
        computer = computer + [e for e in current_session(now) if e["start"] not in starts]
        begin = zones.to_utc(datetime.datetime.combine(
            datetime.date.fromisoformat(date), datetime.time.min),
            zones.system_zone() or common.kimai_timezone(config))
        end = now
    else:
        begin, end = zones.day_bounds_utc(config, date)
    day = Day(date, phone, cut_at(computer, end, begin))
    if why:
        raise PhoneUnavailable(day, why)
    return day


class Personal:
    """Decides which computer time is filed under a personal project."""

    def __init__(self, config: dict, customers: list):
        self.config = config
        self.mappings = common.load_project_mappings()
        projects = common.list_kimai_projects(config)
        names = {c.lower() for c in customers}
        self.customer = {p["id"]: p.get("customer") for p in projects}
        self.personal = {p["id"] for p in projects
                         if (p.get("parentTitle") or "").lower() in names}

    def entries(self, computer: list) -> list:
        """An app or site first seen today has no project until midnight, so
        it counts as work until then."""
        def resolve(key):
            return common.resolve_mapping(
                key, mappings, self.config.get("default_project_id"),
                self.config.get("default_activity_id"), self.config, self.customer)

        mappings = self.mappings
        entries, extra = common.assign_context(
            common.split_by_title(computer, self.config, mappings),
            self.config, resolve, self.customer)
        mappings = {**mappings, **extra}
        return [e for e in entries if resolve(common.entry_key(e))[0] in self.personal]


def detox_minutes(day: Day, personal, on_trip: bool) -> float:
    phone = [e for e in day.phone
             if not (on_trip and e.get("category") in TRAVEL_CATEGORIES)]
    apart = tracker.subtract_intervals(personal.entries(day.computer),
                                       tracker.entry_intervals(phone))
    return minutes(phone) + minutes(apart)


# ---------------------------------------------------------------------------
# Trips
# ---------------------------------------------------------------------------

class Trips:
    def __init__(self, config: dict):
        self.config = config
        self.spans = self.moves = None

    def _load(self):
        """Read on first use, so that a bad file stops only what needs it."""
        if self.spans is not None:
            return
        self.moves, spans = set(), []
        for t in zones.trips(self.config):
            spans.append((t["start_date"], t["end_date"]))
            for part in [t] + t["legs"]:
                self.moves |= {part["start_date"], part.get("end_date")}
        self.spans = spans

    def on_trip(self, date: str) -> bool:
        self._load()
        return any(a <= date <= b for a, b in self.spans)

    def travel_day(self, date: str) -> bool:
        """A day that changes zone, or starts or ends a stop. The zones are
        those at 04:00, so a change during a day shows in the next one's."""
        self._load()
        z = zones.day_zones(self.config, date, shift(date, 1))
        return date in self.moves or len(set(z.values())) > 1


# ---------------------------------------------------------------------------
# Sending
# ---------------------------------------------------------------------------

def send_ntfy(config: dict, title: str, body: str, tag: str = None):
    """Raises unless the server confirms the message."""
    env = {}
    with open(os.path.expanduser(config["screen_time"]["ntfy_env_file"])) as f:
        for line in f:
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.strip().split("=", 1)
                env[k.replace("export ", "").strip()] = v.strip().strip("'\"")
    payload = {"topic": settings(config)["ntfy_topic"], "title": title, "message": body}
    if tag:
        payload["tags"] = [tag]
    req = urllib.request.Request(
        env["NTFY_URL"].rstrip("/") + "/", data=json.dumps(payload).encode(), method="POST",
        headers={"Authorization": f"Bearer {env['NTFY_TOKEN']}",
                 "Content-Type": "application/json", "User-Agent": common.KIMAI_USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as resp:
        if not json.loads(resp.read()).get("id"):
            raise RuntimeError("ntfy did not confirm the message")


def in_meeting(config: dict, date: str, now: datetime.datetime) -> bool:
    if not config.get("calendar_sync_enabled"):
        return False
    try:
        return any(m["start"] <= now < m["end"]
                   for m in calendar_sync.qualifying_meetings(config, date, days_around=1))
    except Exception as e:
        log.warning(f"Could not check the calendar ({e}); sending anyway")
        return False


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

def load_state() -> dict:
    """{"sent": {date: [message kinds]}, "results": {date: {...}}, "detox_started": date}"""
    try:
        with open(STATE_PATH) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def save_state(state: dict):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=1, sort_keys=True)
    os.replace(tmp, STATE_PATH)


def streak(results: dict) -> int:
    """Wins in a row up to the last day with a result. Days without one
    neither add to the streak nor break it."""
    n = 0
    for date in sorted(results, reverse=True):
        won = results[date].get("win")
        if won is None:
            continue
        if not won:
            break
        n += 1
    return n


# ---------------------------------------------------------------------------
# The run
# ---------------------------------------------------------------------------

class Run:
    """One pass. `fetch(date)` returns a Day and `send(title, body, tag)`
    delivers a message or raises; both are passed in so a pass can be replayed."""

    def __init__(self, config, local_now, now, state, fetch, send, trips, personal,
                 meeting=lambda: False, save=lambda state: None):
        self._save = save
        self.config, self.cfg = config, settings(config)
        self.local, self.now, self.state = local_now, now, state
        self.today = day_str(local_now.date())
        self._fetch, self._send, self.trips, self._personal = fetch, send, trips, personal
        self._meeting = meeting
        self._days = {}

    def day(self, date: str) -> Day:
        if date not in self._days:
            self._days[date] = self._fetch(date)
        return self._days[date]

    @property
    def personal(self):
        if callable(self._personal):
            self._personal = self._personal()
        return self._personal

    def detox(self, day: Day) -> float:
        return detox_minutes(day, self.personal, self.trips.on_trip(day.date))

    def sent(self, kind: str) -> bool:
        return kind in self.state.setdefault("sent", {}).get(self.today, [])

    def deliver(self, kind: str, title: str, body: str, tag: str) -> bool:
        """Send, then record. A message that fails is tried again next run."""
        if self._meeting():
            log.info(f"{kind}: held, a meeting is under way")
            return False
        try:
            self._send(title, body, tag)
        except Exception as e:
            log.error(f"{kind}: not delivered ({e}); will retry")
            return False
        self.state["sent"].setdefault(self.today, []).append(kind)
        self._save(self.state)      # now: a run cut short must not send it twice
        log.info(f"{kind}: sent {title!r}")
        return True

    def go(self):
        if not QUIET_BEFORE <= self.local.hour < QUIET_FROM:
            return
        steps = []
        if self.cfg["detox_enabled"]:
            # Days before detox mode was first on never count.
            self.state.setdefault("detox_started", self.today)
            steps += [self.results, self.checkin]
        if self.cfg["alerts_enabled"]:
            steps.append(self.alerts)
        for step in steps:
            # One source being down must not cost the other messages.
            try:
                step()
            except Exception as e:
                log.error(f"{step.__name__}: {type(e).__name__}: {e}")
        old = shift(self.today, -60)
        self.state["sent"] = {d: k for d, k in self.state.get("sent", {}).items() if d >= old}

    # -- limits ------------------------------------------------------------

    def fresh(self, day: Day) -> str:
        if not day.phone_until:
            return "No phone data yet today."
        local = day.phone_until + (self.local - self.now)
        return f"Phone data up to {min(local, self.local):%H:%M}."

    def alerts(self):
        if self.sent("phone") and self.sent("total"):
            return
        try:
            day = self.day(self.today).until(self.now)
        except PhoneUnavailable as e:
            # The computer alone can be over the total limit.
            log.warning(str(e))
            day = e.day.until(self.now)
        phone, total = day.phone_minutes(), day.total_minutes()
        limit = self.cfg["phone_limit_minutes"]
        if phone >= limit and not self.sent("phone"):
            app, m = day.top_app()
            top = f" Most used: {app}, {hm(m)}." if app else ""
            self.deliver("phone", f"Phone: {hm(phone)} today",
                         f"Your limit is {hm(limit)}. {self.fresh(day)}{top}", "iphone")
        limit = self.cfg["total_limit_minutes"]
        if total >= limit and not self.sent("total"):
            self.deliver("total", f"Phone and computer: {hm(total)} today",
                         f"Your limit is {hm(limit)}. Phone {hm(phone)}, computer "
                         f"{hm(day.computer_minutes())}; time on both counts once. "
                         f"{self.fresh(day)}", "computer")

    # -- detox mode --------------------------------------------------------

    def base_for(self, date: str):
        """The last full day before `date` with phone data and no travel."""
        for i in range(1, 8):
            d = shift(date, -i)
            if d < shift(self.today, -LOOKBACK_DAYS):
                break
            if not self.trips.travel_day(d) and self.day(d).phone:
                return self.day(d)
        return None

    def name(self, base: str, date: str) -> str:
        """How a message about `date` refers to the day it is compared with."""
        if base == shift(date, -1):
            return "yesterday" if date == self.today else "the day before"
        return f"{datetime.date.fromisoformat(base):%A}"

    def checkin(self):
        if self.sent("checkin") or not CHECKIN_FROM <= self.local.hour < CHECKIN_UNTIL:
            return
        if self.trips.travel_day(self.today):
            return
        day = self.day(self.today).until(self.now)
        base = self.base_for(self.today)
        if base is None or not day.phone:
            return
        # Compare both days up to the newest phone data. Up to now, a late
        # upload would look like less phone time. Wait a while for a stale one.
        upto = min(day.phone_until, self.now)
        if self.now - upto > STALE and self.local.hour < CHECKIN_ANYWAY:
            return
        z = zones.day_zones(self.config, base.date, self.today)
        begins = {d: zones.to_utc(datetime.datetime.combine(
            datetime.date.fromisoformat(d), datetime.time.min), z[d]) for d in (base.date, self.today)}
        if min(common.parse_z(e["start"]) for e in day.phone) < begins[self.today]:
            log.info("checkin: skipped, the phone is not in the zone the schedule says")
            return
        at = datetime.datetime.combine(self.local.date(), datetime.time.min) + (upto - begins[self.today])
        same_time = begins[base.date] + (upto - begins[self.today])
        so_far, before = self.detox(day.until(upto)), self.detox(base.until(same_time))
        diff = before - so_far
        when = self.name(base.date, self.today)
        skip = TRAVEL_CATEGORIES if self.trips.on_trip(self.today) else frozenset()
        app, _ = day.top_app(skip)
        facts = (f"Phone and personal computer time by {at:%H:%M}: {hm(so_far)}, "
                 f"against {hm(before)} {when}.")
        if diff >= 1:
            title = f"{hm(diff)} less than {when}"
            tip = f" Keep {app} closed until dinner to stay ahead." if app else ""
            self.deliver("checkin", title, facts + tip, "seedling")
        else:
            title = f"{hm(-diff)} more than {when}" if diff <= -1 else f"Level with {when}"
            tip = f" Leave {app} closed this afternoon to get back in front." if app else ""
            self.deliver("checkin", title, facts + tip, "hourglass_flowing_sand")

    def score(self, date: str) -> dict:
        if self.trips.travel_day(date):
            return {"win": None, "why": "travel day"}
        if not self.day(date).phone:
            return {"win": None, "why": "no phone data"}
        used = self.detox(self.day(date))
        base = self.base_for(date)
        before = self.detox(base) if base else None
        if base is None and used >= self.cfg["win_floor_minutes"]:
            return {"win": None, "why": "nothing to compare with", "minutes": round(used)}
        return {"win": used < self.cfg["win_floor_minutes"] or used < before,
                "minutes": round(used),
                "before": round(before) if base else None,
                "base": base.date if base else None}

    def results(self):
        """Score every finished day since the start, then tell him about
        yesterday. Days the Mac slept through are scored but not announced."""
        results = self.state.setdefault("results", {})
        yesterday = shift(self.today, -1)
        date = max(self.state["detox_started"], shift(self.today, -6))
        while date <= yesterday:
            if date not in results:
                # Phone data from a later day shows the phone has uploaded
                # since this one ended. Until then its evening may be missing.
                later = (shift(self.today, -n) for n in range(6))
                if not any(d > date and self.day(d).phone for d in later):
                    break
                got = self.score(date)
                results[date] = got
                log.info(f"result {date}: {got}")
            date = shift(date, 1)
        r = results.get(yesterday)
        if not r or r["win"] is None or self.sent("result"):
            return
        facts = f"{hm(r['minutes'])} of phone and personal computer time"
        if r.get("base"):
            diff = r["before"] - r["minutes"]
            than = self.name(r["base"], yesterday)
            facts += (f", {hm(abs(diff))} {'less' if diff > 0 else 'more'} than {than}"
                      if diff else f", the same as {than}")
        if not r["win"]:
            self.deliver("result", f"Yesterday: {hm(r['minutes'])}",
                         f"{facts}. Today is a new start.", "sunrise")
            return
        n = streak(results)
        body = f"{facts}. Streak: {n} {'day' if n == 1 else 'days'}."
        if r["minutes"] < self.cfg["win_floor_minutes"]:
            body += f" You stayed under {hm(self.cfg['win_floor_minutes'])}."
        wins = sum(1 for x in results.values() if x.get("win"))
        # Counted from what was announced, so a treat earned on a day that got
        # no message is named in the next one.
        rewards, given = self.cfg["rewards"], self.state.get("rewards_given", 0)
        earned = wins // WINS_PER_REWARD
        if rewards and earned > given:
            names = [rewards[i % len(rewards)] for i in range(given, earned)]
            body += f" Treat earned: {', '.join(names)}."
        if self.deliver("result", "Yesterday was a win", body, "trophy"):
            self.state["rewards_given"] = max(earned, given)


def main(args: list) -> int:
    dry = "--dry-run" in args
    os.umask(0o077)     # the log and the state name apps and meetings
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.StreamHandler()] if dry else [logging.FileHandler(LOG_PATH)],
        force=True)
    config = common.load_config()
    if "--test" in args:
        send_ntfy(config, "Screen time alerts are on",
                  "Messages from the time tracker arrive here.", "white_check_mark")
        return 0
    if not config.get("screen_time"):
        log.info("screen_time is not set in config.json; nothing to do")
        return 0

    with open(STATE_PATH + ".lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            log.info("another run is under way")
            return 0
        local = datetime.datetime.now()
        now = datetime.datetime.now(UTC).replace(tzinfo=None)
        today = day_str(local.date())
        state = load_state()

        def show(title, body, tag):
            print(f"\nWOULD SEND  {title}\n            {body}")

        run = Run(config, local, now, state,
                  fetch=lambda d: fetch_day(config, d, now),
                  send=show if dry else lambda *m: send_ntfy(config, *m),
                  trips=Trips(config),
                  personal=lambda: Personal(config, settings(config)["personal_customers"]),
                  meeting=lambda: in_meeting(config, today, now),
                  save=(lambda s: None) if dry else save_state)
        if dry:
            try:
                day = run.day(today).until(now)
            except PhoneUnavailable as e:
                print(e)
                day = e.day.until(now)
            try:
                detox = hm(run.detox(day))
            except Exception as e:
                detox = f"unknown ({e})"
            print(f"{today} {local:%H:%M}  phone {hm(day.phone_minutes())}, computer "
                  f"{hm(day.computer_minutes())}, total {hm(day.total_minutes())}, "
                  f"detox {detox}. {run.fresh(day)}")
        run.go()
        if not dry:
            save_state(state)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
