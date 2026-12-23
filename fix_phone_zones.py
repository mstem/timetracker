#!/usr/bin/env python3
"""One-off repair: phone time from trips that was read as home time.

RescueTime stamps phone time with the phone's own clock. Until zones.py, every
stamp was read as `rescuetime_timezone`, so phone entries from days away sit
hours off in logs/android/ and in Kimai, and were trimmed against the wrong
computer time.

    python3 fix_phone_zones.py FROM UNTIL            show the changes, write nothing
    python3 fix_phone_zones.py FROM UNTIL --apply    snapshot, then make them

Give only days fetched before zones.py was in use. A day already repaired (it
has a copy in logs/android-before-zones/) is skipped.
"""

import datetime
import json
import os
import re
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

import android_sync
import calendar_sync
import common
import tracker
import zones

UTC = datetime.timezone.utc
BACKUP_DIR = os.path.join(common.LOGS_DIR, "android-before-zones")


def replaced(entries: list, zone_was: str, z: str, z_next: str, landed: bool = False) -> list:
    """The day's entries moved from the zone they were read in to the real one."""
    def clock(e):
        return common.parse_z(e["start"]).replace(tzinfo=UTC).astimezone(
            ZoneInfo(zone_was)).replace(tzinfo=None)

    def bucket(c):
        return c.replace(minute=c.minute - c.minute % 5, second=0)

    # Entries late in a full bucket can spill past midnight; they stay with it.
    day = min(clock(e) for e in entries).date()
    last = datetime.datetime.combine(day, datetime.time(23, 55))
    of = [min(bucket(clock(e)), last) for e in entries]
    placed = zones.place_clocks(of, z, z_next, landed)
    out = []
    for e, b in zip(entries, of):
        start = placed[b] + (clock(e) - b)
        end = start + datetime.timedelta(seconds=e["seconds"])
        out.append({**e, "start": android_sync._stamp(start), "end": android_sync._stamp(end)})
    return sorted(out, key=lambda e: e["start"])


def groups(entries: list, taken: list) -> dict:
    return {k: g for k, g in tracker.aggregate_entries(
        tracker.subtract_intervals(entries, taken)).items()
        if g["seconds"] >= tracker.MIN_ENTRY_SECONDS}


def span(g: dict) -> tuple:
    start = common.parse_z(g["start"])
    return start, start + datetime.timedelta(seconds=g["seconds"])


def kimai_entries(config: dict, date: str) -> list:
    """The day's phone timesheets, with UTC start and end added."""
    day, one = datetime.date.fromisoformat(date), datetime.timedelta(days=1)
    rows = common.kimai_request(config, "GET", (
        f"/timesheets?begin={day - one}T00:00:00&end={day + one}T23:59:59&size=500"))
    if len(rows) == 500:
        raise RuntimeError(f"{date}: more timesheets than one page holds")
    for r in rows:
        for k in ("begin", "end"):
            r["_" + k] = datetime.datetime.strptime(r[k], "%Y-%m-%dT%H:%M:%S%z").astimezone(
                UTC).replace(tzinfo=None)
    return [r for r in rows if "android" in (r.get("tags") or [])]


def plan_day(config: dict, date: str, z: str, z_next: str) -> dict:
    was = config["rescuetime_timezone"]
    old = android_sync.load_day(date)
    new = replaced(old, was, z, z_next, zones.lands_on(config, date))
    mac_then = tracker.entry_intervals(
        tracker.load_entries(os.path.join(common.LOGS_DIR, f"{date}.json")))

    def meetings(cfg):
        return [(m["start"], m["end"]) for m in calendar_sync.qualifying_meetings(
            cfg, date, days_around=1, strict=True)]

    before = groups(old, mac_then + meetings({**config, "lifelog_url": None}))
    after = groups(new, tracker.mac_intervals(date) + meetings(config))
    # Kimai's date can differ from the phone's: keep the rows in the day's span.
    first = min(common.parse_z(e["start"]) for e in old) - datetime.timedelta(minutes=1)
    last = max(common.parse_z(e["end"]) for e in old)
    rows = [r for r in kimai_entries(config, date) if first <= r["_begin"] <= last]
    plan = {"date": date, "zone": z, "zone_next": z_next, "entries": new, "move": [], "delete": [],
            "add": [], "same": 0, "unmatched": [], "rows": rows}
    left = list(rows)
    for key, g in sorted(before.items(), key=lambda kv: kv[1]["start"]):
        begin, _ = span(g)
        # Project edits made by hand in Kimai keep their time, so match on time
        # and app. An app with too generic a name is described as "other".
        names = [t.lower()[:40] for t in g["titles"]] + ["other ("]
        hit = next((r for r in left if abs((r["_begin"] - begin).total_seconds()) < 60
                    and abs(r["duration"] - g["seconds"]) < 60
                    and any(n in (r.get("description") or "").lower() for n in names)), None)
        if hit is None:
            plan["unmatched"].append((key, g))
            continue
        left.remove(hit)
        if key not in after:
            plan["delete"].append(hit)
        elif span(after[key]) == (hit["_begin"], hit["_end"]):
            plan["same"] += 1
        else:
            plan["move"].append((hit, key, after[key]))
    plan["add"] = [(k, g) for k, g in after.items() if k not in before]
    plan["left"] = left
    return plan


def renamed(row: dict, text: str) -> bool:
    """True when `text` differs from the entry's description by more than its
    minutes: someone named it by hand, so the name stays."""
    def bare(t):
        return re.sub(r"\((?:\d+h)?(?:\d+m)?\)|\s", "", t or "")
    return bare(row.get("description")) != bare(text)


def apply_day(config: dict, plan: dict) -> list:
    """Make one day's changes. Returns the new entries Kimai refused: the day
    is still marked repaired, since a second run would repeat the rest."""
    failed = []
    date = plan["date"]
    for r, key, g in plan["move"]:
        begin, end = span(g)
        body = {"begin": common.kimai_local_time(begin, config),
                "end": common.kimai_local_time(end, config)}
        text = tracker.describe_group(key, g)
        if not renamed(r, text):
            body["description"] = text
        common.kimai_request(config, "PATCH", f"/timesheets/{r['id']}", body)
    for r in plan["delete"]:
        common.kimai_request(config, "DELETE", f"/timesheets/{r['id']}")
    if plan["add"]:
        mappings, cats = common.load_project_mappings(), android_sync.load_categories()
        category = {common.entry_key(e): e.get("category") for e in plan["entries"]}

        def resolve(key):
            m = mappings.get(key) or {}
            if not m.get("project"):
                m = cats.get(category.get(key)) or {}
            return (m.get("project") or config["default_project_id"],
                    m.get("activity") or config["default_activity_id"])

        for key, g in plan["add"]:
            if tracker._post_groups(config, date, {key: g}, resolve, tags="android")[1]:
                failed.append((key, g["start"], g["seconds"]))
    os.makedirs(BACKUP_DIR, exist_ok=True)
    shutil.copy2(android_sync.android_log_path(date), os.path.join(BACKUP_DIR, f"{date}.json"))
    android_sync.write_day(date, plan["entries"])
    return failed


def main(args: list) -> int:
    dates = [a for a in args if not a.startswith("--")]
    if len(dates) != 2:
        print(__doc__)
        return 2
    config = common.load_config()
    first, last = (datetime.date.fromisoformat(d) for d in dates)
    z = zones.day_zones(config, first, last + datetime.timedelta(days=1))
    home = config["rescuetime_timezone"]
    days = []
    d = first
    while d <= last:
        date, after = d.isoformat(), (d + datetime.timedelta(days=1)).isoformat()
        d += datetime.timedelta(days=1)
        if {z[date], z[after]} == {home} or os.path.exists(os.path.join(BACKUP_DIR, f"{date}.json")) \
                or not android_sync.load_day(date):
            continue
        days.append((date, z[date], z[after]))
    with ThreadPoolExecutor(6) as pool:
        plans = list(pool.map(lambda day: plan_day(config, *day), days))
    for p in plans:
        date, z_was, z_after = p["date"], p["zone"], p["zone_next"]
        secs_was = sum(r["duration"] for r in p["rows"])
        secs_now = sum(g["seconds"] for _r, _k, g in p["move"]) + sum(g["seconds"] for _k, g in p["add"])
        same = {id(r) for r, _k, _g in p["move"]} | {id(r) for r in p["delete"]}
        secs_now += sum(r["duration"] for r in p["rows"] if id(r) not in same)
        print(f"{date}  {z_was}{'' if z_was == z_after else ' -> ' + z_after}: "
              f"move {len(p['move'])}, delete {len(p['delete'])}, add {len(p['add'])}, "
              f"unchanged {p['same']}, not matched {len(p['unmatched'])}, other {len(p['left'])}; "
              f"{secs_was // 60}m -> {secs_now // 60}m")
        if "--detail" in args:
            for r, key, g in p["move"]:
                b, e = span(g)
                print(f"    {r['_begin']:%d %H:%M} ({r['duration'] // 60}m) -> {b:%d %H:%M} "
                      f"({g['seconds'] // 60}m)  {key}")
            for r in p["delete"]:
                print(f"    DELETE {r['_begin']:%d %H:%M} ({r['duration'] // 60}m) {r['description'][:60]!r}")
            for key, g in p["add"]:
                print(f"    ADD {g['start']} ({g['seconds'] // 60}m) {key}")
            for key, g in p["unmatched"]:
                print(f"    NOT IN KIMAI {g['start']} ({g['seconds'] // 60}m) {key}")
            for r in p["left"]:
                print(f"    LEFT ALONE {r['_begin']:%d %H:%M} ({r['duration'] // 60}m) {r['description'][:60]!r}")
    if "--apply" not in args:
        print("\nNothing written. Add --apply to make these changes.")
        return 0
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    snap = os.path.join(common.BASE_DIR, f"phone-zones-snapshot-{stamp}.json")
    with open(snap, "w") as f:
        json.dump([r for p in plans for r in p["rows"]], f, indent=1, default=str)
    print(f"Snapshot: {snap}")
    missing = 0
    for p in plans:
        failed = apply_day(config, p)
        missing += len(failed)
        print(f"{p['date']} " + (f"NEW ENTRIES REFUSED, add them by hand: {failed}"
                                 if failed else "done"))
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
