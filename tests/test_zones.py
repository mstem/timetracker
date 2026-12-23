"""Tests for zones.py and the placing of phone time. No network.

Run: python3 -m unittest discover tests
"""
import datetime
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import android_sync  # noqa: E402
import calendar_sync  # noqa: E402
import tracker  # noqa: E402
import zones  # noqa: E402

LIS, JKT, NYC, TYO = "Europe/Lisbon", "Asia/Jakarta", "America/New_York", "Asia/Tokyo"
CFG = {"lifelog_url": "https://lifelog.test", "lifelog_token_file": "/nope",
       "rescuetime_api_key": "k", "kimai_timezone": LIS, "min_duration_seconds": {"android": 1}}
D = datetime.datetime


def span(first, last, zone_at):
    """{date: zone} from first to last; zone_at is [(from date, zone)]."""
    out, d, end = {}, datetime.date.fromisoformat(first), datetime.date.fromisoformat(last)
    while d <= end:
        out[d.isoformat()] = [z for f, z in zone_at if f <= d.isoformat()][-1]
        d += datetime.timedelta(days=1)
    return out


TRIP = span("2009-11-20", "2010-01-25", [
    ("2009-11-20", LIS), ("2009-11-26", NYC), ("2009-11-29", LIS),
    ("2009-12-16", JKT), ("2010-01-17", TYO), ("2010-01-19", LIS)])


class ZonesCase(unittest.TestCase):
    def setUp(self):
        zones._retry_after = None
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(zones, "CACHE_PATH", os.path.join(self.tmp.name, "z.json"))
        p.start()
        self.addCleanup(p.stop)
        f = mock.patch.object(zones, "_fetch",
                              side_effect=lambda c, a, b: dict(TRIP))
        self.fetch = f.start()
        self.addCleanup(f.stop)
        s = mock.patch.object(zones, "system_zone", return_value=LIS)
        self.system = s.start()
        self.addCleanup(s.stop)


class DayZones(ZonesCase):
    def test_without_lifelog_every_day_is_the_configured_zone(self):
        got = zones.day_zones({"rescuetime_timezone": JKT}, "2009-12-01", "2009-12-02")
        self.assertEqual(got, {"2009-12-01": JKT, "2009-12-02": JKT})
        self.fetch.assert_not_called()

    def test_an_answer_is_reused(self):
        zones.day_zones(CFG, "2009-12-16", "2009-12-17")
        zones.day_zones(CFG, "2009-12-16", "2009-12-17")
        self.assertEqual(self.fetch.call_count, 1)

    def test_an_old_answer_is_refreshed_and_survives_an_outage(self):
        zones.day_zones(CFG, "2009-12-16", "2009-12-17")
        cache = zones._load_cache()
        cache["fetched_at"] = "2009-01-01T00:00:00+00:00"
        zones._save_cache(cache)
        self.fetch.side_effect = OSError("down")
        got = zones.day_zones(CFG, "2009-12-16", "2009-12-17")
        self.assertEqual(got["2009-12-16"], JKT)
        self.assertEqual(self.fetch.call_count, 2)

    def test_an_outage_with_no_earlier_answer_raises(self):
        self.fetch.side_effect = OSError("down")
        with self.assertRaises(zones.ZonesUnavailable):
            zones.day_zones(CFG, "2009-12-16", "2009-12-17")

    def test_days_meet_across_a_zone_change(self):
        for a, b in (("2009-12-15", "2009-12-16"), ("2010-01-18", "2010-01-19")):
            self.assertEqual(zones.day_bounds_utc(CFG, a)[1], zones.day_bounds_utc(CFG, b)[0])

    def test_calendar_day_is_the_day_where_he_was(self):
        self.assertEqual(calendar_sync._day_window_utc("2009-12-18", CFG),
                         ("2009-12-17T17:00:00+00:00", "2009-12-18T17:00:00+00:00"))

    def test_calendar_falls_back_to_the_kimai_day(self):
        self.fetch.side_effect = OSError("down")
        self.assertEqual(calendar_sync._day_window_utc("2009-12-18", CFG)[0],
                         "2009-12-18T00:00:00+00:00")


class PhoneTimes(ZonesCase):
    def place(self, day, *hhmm, now=D(2010, 3, 1)):
        fields = [f"{day}T{t}:00" for t in hhmm]
        got = android_sync.place_buckets(fields, CFG, now=now)
        return [got[f].strftime("%d %H:%M") for f in fields]

    def test_at_home(self):
        self.assertEqual(self.place("2009-12-10", "09:00", "23:55"), ["10 09:00", "10 23:55"])

    def test_away(self):
        self.assertEqual(self.place("2009-12-22", "09:00", "23:55"), ["22 02:00", "22 16:55"])

    def test_flight_day_that_ends_before_landing_keeps_the_zone_it_started_in(self):
        self.assertEqual(self.place("2009-12-15", "00:10", "14:50", "20:50", "23:50"),
                         ["15 00:10", "15 14:50", "15 20:50", "15 23:50"])

    def test_long_flight_east_lands_the_next_day_whatever_the_gaps(self):
        self.assertEqual(self.place("2009-12-15", "05:00", "13:30", "18:00", "20:30"),
                         ["15 05:00", "15 13:30", "15 18:00", "15 20:30"])

    def landing(self, *hhmm):
        clocks = [D.strptime(f"2009-12-16 {h}", "%Y-%m-%d %H:%M") for h in hhmm]
        got = zones.place_clocks(clocks, LIS, "Asia/Jakarta", landed=True)
        return [f"{got[c]:%d %H:%M}" for c in clocks]

    def test_the_day_a_long_flight_east_lands(self):
        self.assertEqual(self.landing("11:00", "17:00"), ["16 04:00", "16 10:00"])
        self.assertEqual(self.landing("00:30", "11:00", "17:00"), ["16 00:30", "16 04:00", "16 10:00"])

    def test_a_stop_starting_that_day_means_it_landed(self):
        path = os.path.join(self.tmp.name, "trips.json")
        with open(path, "w") as f:
            json.dump({"trips": [{"start_date": "2009-12-15", "end_date": "2009-12-30", "legs": [
                {"start_date": "2009-12-15", "end_date": "2009-12-16"},
                {"start_date": "2009-12-16", "end_date": "2009-12-30"}, {"start_date": "2009-12-20"}]}]}, f)
        config = {"trips_file": path}
        self.assertEqual([zones.lands_on(config, d) for d in ("2009-12-15", "2009-12-16", "2009-12-20", "2009-12-30")],
                         [False, True, True, True])
        self.assertFalse(zones.lands_on({}, "2009-12-16"))
        self.assertEqual(zones.trips({"trips_file": "<optional>"}), [])
        with open(path, "w") as f:
            f.write("{")
        with self.assertRaises(zones.ZonesUnavailable):
            zones.lands_on(config, "2009-12-16")

    def test_short_flight_east_switches_in_the_quiet_stretch(self):
        with mock.patch.dict(TRIP, {"2009-12-16": "Europe/Paris"}):
            self.assertEqual(self.place("2009-12-15", "01:00", "08:00", "12:00", "13:00"),
                             ["15 01:00", "15 08:00", "15 11:00", "15 12:00"])

    def test_flight_west_switches_in_the_quiet_stretch(self):
        self.assertEqual(self.place("2009-11-25", "00:20", "09:00", "10:00", "14:00", "15:00"),
                         ["25 00:20", "25 09:00", "25 10:00", "25 19:00", "25 20:00"])

    def test_the_night_before_a_flight_is_not_the_switch(self):
        got = self.place("2009-11-25", "00:20", "07:00", "09:00", "12:00", "15:00")
        self.assertEqual(got[1], "25 07:00")

    def test_a_placement_in_the_future_uses_the_macs_zone(self):
        self.system.return_value = JKT
        now = D(2009, 12, 10, 5, 0)     # noon in Jakarta on a day planned as Lisbon
        self.assertEqual(self.place("2009-12-10", "09:00", "11:55", now=now),
                         ["10 02:00", "10 04:55"])

    def test_no_zone_that_fits_raises(self):
        with self.assertRaises(ValueError):
            self.place("2009-12-10", "12:00", now=D(2009, 12, 10, 5, 0))

    def test_entries_carry_the_placed_times(self):
        rows = [{"Date": "2009-12-22T09:00:00", "Time Spent (seconds)": 120,
                 "Activity": "Instagram for Android", "Category": "General Social Networking"}]
        with mock.patch.object(android_sync, "FUTURE_SLACK", datetime.timedelta(days=9999)):
            e = android_sync.rows_to_entries(rows, CFG)[0]
        self.assertEqual((e["start"], e["end"]), ("2009-12-22T02:00:00Z", "2009-12-22T02:02:00Z"))

    def test_a_zone_outage_leaves_the_day_unfetched(self):
        self.fetch.side_effect = OSError("down")
        rows = [{"Date": "2009-12-22T09:00:00", "Time Spent (seconds)": 120, "Activity": "X"}]
        with mock.patch.object(android_sync, "fetch_rows", return_value=rows), \
                mock.patch.object(android_sync, "write_day") as write, \
                mock.patch.object(android_sync, "load_day", return_value=[]), \
                self.assertLogs(android_sync.log, "ERROR"):
            self.assertEqual(android_sync.sync_day({**CFG, "android_sync_enabled": True},
                                                   "2009-12-22"), [])
        write.assert_not_called()


class MacLogs(unittest.TestCase):
    def test_reads_the_days_either_side(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(tracker, "LOGS_DIR", tmp):
            with open(os.path.join(tmp, "2009-12-21.json"), "w") as f:
                json.dump([{"start": "2009-12-21T19:00:00Z", "end": "2009-12-21T19:30:00Z", "seconds": 1800}], f)
            self.assertEqual(len(tracker.mac_intervals("2009-12-22")), 1)
            self.assertEqual(tracker.mac_intervals("2009-12-24"), [])
            with open(os.path.join(tmp, "2009-12-23.json"), "w") as f:
                f.write("[{")
            with mock.patch.object(tracker.log, "warning"):
                self.assertEqual(len(tracker.mac_intervals("2009-12-22")), 1)


class LifelogDown(unittest.TestCase):
    def test_one_failure_is_not_repeated_on_every_call(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(zones, "CACHE_PATH", os.path.join(tmp, "z.json")), \
                mock.patch.object(zones, "_retry_after", None), \
                mock.patch.object(zones, "configured", return_value=True), \
                mock.patch.object(zones, "_fetch", side_effect=OSError("down")) as fetch:
            for _ in range(3):
                with self.assertRaises(zones.ZonesUnavailable):
                    zones.day_zones({}, "2009-12-22", "2009-12-23")
            self.assertEqual(fetch.call_count, 1)


class RepairDay(unittest.TestCase):
    def test_a_name_given_by_hand_stays(self):
        import fix_phone_zones as fix
        self.assertTrue(fix.renamed({"description": "Mail"}, "other (4m)"))
        self.assertFalse(fix.renamed({"description": "Maps (1h4m)"}, "Maps (58m)"))

    def test_names_only_the_entries_kimai_refused(self):
        import fix_phone_zones as fix
        plan = {"date": "2009-12-22", "move": [], "delete": [], "entries": [],
                "add": [(k, {"start": "s", "seconds": 60}) for k in ("a", "b")]}
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(fix, "BACKUP_DIR", tmp), \
                mock.patch.object(fix.shutil, "copy2"), \
                mock.patch.object(fix.android_sync, "write_day"), \
                mock.patch.object(fix.android_sync, "load_categories", return_value={}), \
                mock.patch.object(fix.common, "load_project_mappings", return_value={}), \
                mock.patch.object(fix.tracker, "_post_groups",
                                  side_effect=lambda c, d, g, r, tags: (0, 1) if "b" in g else (1, 0)):
            self.assertEqual(fix.apply_day({}, plan), [("b", "s", 60)])


class MeetingsOnce(ZonesCase):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(calendar_sync, "SYNCED_PATH", os.path.join(self.tmp.name, "s.json"))
        p.start()
        self.addCleanup(p.stop)
        self.posts = []

    def sync(self, date, *starts, uid="a", series=False):
        found = [{"uid": uid, "id": f"{uid}@{s:%d}" if series else uid, "summary": "Call", "guests": ["x@y"], "start": s,
                  "end": s + datetime.timedelta(minutes=30)} for s in starts]
        with mock.patch.object(calendar_sync, "qualifying_meetings", return_value=found), \
                mock.patch.object(calendar_sync, "_classify_meeting", return_value=(1, 1)), \
                mock.patch.object(calendar_sync.common, "ensure_kimai_tag"), \
                mock.patch("builtins.print"), \
                mock.patch.object(calendar_sync.common, "kimai_request",
                                  side_effect=lambda c, m, p, b: self.posts.append(b["begin"])):
            return calendar_sync.sync_day(CFG, date)

    def test_a_meeting_in_two_days_windows_is_posted_once(self):
        self.sync("2009-12-22", D(2009, 12, 22, 18))
        self.assertEqual(len(self.sync("2009-12-23", D(2009, 12, 22, 18))), 1)
        self.assertEqual(len(self.posts), 1)

    def test_a_record_from_before_counts_for_its_own_kimai_day(self):
        calendar_sync._save_synced({"2009-12-22": ["a"]})
        self.sync("2009-12-23", D(2009, 12, 22, 18), D(2009, 12, 23, 9), series=True)
        self.assertEqual(self.posts, ["2009-12-23T09:00:00"])

    def test_a_daily_series_is_posted_every_day(self):
        self.sync("2009-12-22", D(2009, 12, 22, 9), series=True)
        self.sync("2009-12-23", D(2009, 12, 23, 9), series=True)
        self.assertEqual(len(self.posts), 2)

    def test_a_meeting_moved_after_it_was_posted_is_not_posted_again(self):
        self.sync("2009-12-22", D(2009, 12, 22, 14))
        self.sync("2009-12-22", D(2009, 12, 22, 14, 15))
        self.assertEqual(len(self.posts), 1)

    def test_a_meeting_put_off_by_a_day_is_posted_on_its_new_day(self):
        self.sync("2009-12-22", D(2009, 12, 22, 15))
        self.sync("2009-12-23", D(2009, 12, 23, 15))
        self.assertEqual(len(self.posts), 2)

    def test_a_meeting_the_evening_before_a_flight_is_trimmed_and_posted_once(self):
        evening = D(2009, 12, 15, 18)       # Lisbon; the 16th starts at 17:00Z
        self.assertEqual(len(self.sync("2009-12-15", evening)), 1)
        self.assertEqual(len(self.sync("2009-12-16", evening)), 1)
        self.assertEqual(len(self.posts), 1)

    def test_a_neighbor_read_on_the_home_day_leaves_no_gap(self):
        late = D(2009, 12, 23, 2)           # the evening of the 22nd in New York
        with mock.patch.object(zones, "day_zones", side_effect=zones.ZonesUnavailable("down")):
            real = zones.day_bounds_utc
            home = lambda c, d, default=None: (D.fromisoformat(d), D.fromisoformat(d) + datetime.timedelta(days=1)) \
                if "lifelog_url" not in c else real(c, d, default)
            with mock.patch.object(zones, "day_bounds_utc", side_effect=home):
                self.sync("2009-12-22", late)
        self.assertEqual(self.posts, [])
        with mock.patch.dict(TRIP, {d: "America/New_York" for d in ("2009-12-23", "2009-12-24")}):
            self.sync("2009-12-23", late)
        self.assertEqual(len(self.posts), 1)

    def test_a_meeting_running_when_its_day_was_sent_is_posted_the_next_day(self):
        self.sync("2009-12-23", D(2009, 12, 22, 14))
        self.sync("2009-12-24", D(2009, 12, 22, 14))
        self.assertEqual(self.posts, ["2009-12-22T14:00:00"])

    def test_an_edit_counts_as_the_same_meeting_where_kimais_date_differs(self):
        self.sync("2009-12-22", D(2009, 12, 21, 23))        # 06:00 on the 22nd in Jakarta
        self.sync("2009-12-23", D(2009, 12, 21, 23, 15))
        self.assertEqual(len(self.posts), 1)

    def test_one_edited_after_its_day_was_sent_is_not_posted_the_next_day(self):
        self.sync("2009-12-22", D(2009, 12, 22, 14))
        self.sync("2009-12-23", D(2009, 12, 22, 14, 15))
        self.assertEqual(len(self.posts), 1)

    def test_a_meeting_still_to_come_is_not_posted(self):
        soon = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) + datetime.timedelta(minutes=5)
        with mock.patch.object(calendar_sync, "_day_window_utc", return_value=(
                (soon - datetime.timedelta(days=1)).isoformat() + "+00:00",
                (soon + datetime.timedelta(days=1)).isoformat() + "+00:00")):
            self.sync(soon.date().isoformat(), soon)
        self.assertEqual(self.posts, [])

    def test_strict_stops_when_an_account_cannot_be_read(self):
        with mock.patch.object(calendar_sync, "_load_tokens", return_value=[{"refresh_token": "t"}]), \
                mock.patch.object(calendar_sync, "_access_token", side_effect=OSError("expired")), \
                mock.patch.object(calendar_sync.log, "error"):
            self.assertEqual(calendar_sync.qualifying_meetings(CFG, "2009-12-22"), [])
            with self.assertRaises(OSError):
                calendar_sync.qualifying_meetings(CFG, "2009-12-22", strict=True)

    def test_a_long_day_keeps_both_dates_of_a_daily_series(self):
        def event(day, moved=0):
            return {"iCalUID": "a", "id": f"a_{day}", "recurringEventId": "a",
                    "originalStartTime": {"dateTime": f"2009-12-{day}T18:00:00Z"},
                    "start": {"dateTime": f"2009-12-{day}T18:{moved:02}:00Z"},
                    "end": {"dateTime": f"2009-12-{day}T19:00:00Z"}, "attendees": [{"email": "x@y"}]}
        with mock.patch.object(calendar_sync, "_load_tokens", return_value=[{"refresh_token": "t"}]), \
                mock.patch.object(calendar_sync, "_access_token", return_value="t"), \
                mock.patch.object(calendar_sync, "_list_events",
                                  return_value=[event(22), event(23, 15), event(23, 15)]):
            got = calendar_sync.qualifying_meetings(CFG, "2009-12-22")
        self.assertEqual([m["id"] for m in got], ["a@2009-12-22T18:00Z", "a@2009-12-23T18:00Z"])


if __name__ == "__main__":
    unittest.main()
