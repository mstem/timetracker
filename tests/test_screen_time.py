"""Tests for screen_time.py. No network: days, trips and sending are fakes.

Run: python3 -m unittest discover tests
"""
import datetime
import json
import logging
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import screen_time as st  # noqa: E402
import tracker  # noqa: E402

D = datetime.datetime
CFG = {"rescuetime_timezone": "Asia/Jakarta"}
SOCIAL, MAPS = "General Social Networking", "Maps & Regional"


def entry(date, hhmm, mins, app="Instagram", cat=SOCIAL, source="android"):
    """An entry starting at a Jakarta clock time."""
    start = D.strptime(f"{date} {hhmm}", "%Y-%m-%d %H:%M") - datetime.timedelta(hours=7)
    end = start + datetime.timedelta(minutes=mins)
    return {"source": source, "app": app, "category": cat, "seconds": mins * 60,
            "key": f"{source}:{app.lower()}",
            "start": start.strftime("%Y-%m-%dT%H:%M:%SZ"), "end": end.strftime("%Y-%m-%dT%H:%M:%SZ")}


def mac(date, hhmm, mins, app="Code"):
    return entry(date, hhmm, mins, app, None, "app")


class FakeTrips:
    def __init__(self, travel=(), trip=()):
        self.travel, self.trip = set(travel), set(trip)

    def on_trip(self, d):
        return d in self.trip

    def travel_day(self, d):
        return d in self.travel


class FakePersonal:
    def entries(self, computer):
        return [e for e in computer if e["app"] == "YouTube"]


class Case(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        self.days, self.out, self.state, self.trips = {}, [], {}, FakeTrips()
        self.settings, self.meeting, self.broken = {}, False, False

    def at(self, stamp):
        local = D.strptime(stamp, "%Y-%m-%d %H:%M")

        def send(title, body, tag):
            if self.broken:
                raise OSError("down")
            self.out.append((title, body))

        self.out = []
        st.Run({**CFG, "screen_time": self.settings}, local, local - datetime.timedelta(hours=7),
               self.state, lambda d: self.days.get(d, st.Day(d, [], [])), send, self.trips,
               FakePersonal(), lambda: self.meeting).go()
        return [t for t, _ in self.out]

    def put(self, date, phone=(), computer=()):
        self.days[date] = st.Day(date, list(phone), list(computer))


class Limits(Case):
    def test_phone_limit_once_a_day(self):
        self.put("2009-12-22", [entry("2009-12-22", "07:00", 299)])
        self.assertEqual(self.at("2009-12-22 13:00"), [])
        self.put("2009-12-22", [entry("2009-12-22", "07:00", 302)])
        self.assertEqual(self.at("2009-12-22 13:00"), ["Phone: 5h02 today"])
        self.assertIn("Phone data up to 12:02. Most used: Instagram, 5h02.", self.out[0][1])
        self.assertEqual(self.at("2009-12-22 13:30"), [])

    def test_total_counts_shared_time_once(self):
        d = "2009-12-22"
        self.put(d, [entry(d, "06:00", 240)], [mac(d, "08:00", 300)])
        self.assertEqual(self.days[d].total_minutes(), 420)
        self.assertEqual(self.at(f"{d} 13:30"), [])
        self.put(d, [entry(d, "06:00", 240)], [mac(d, "08:00", 360)])
        self.assertEqual(self.at(f"{d} 14:00"), ["Phone and computer: 8h today"])

    def test_time_after_now_does_not_count(self):
        d = "2009-12-22"
        self.put(d, [entry(d, "07:00", 600)])
        self.assertEqual(self.at(f"{d} 11:30"), [])

    def test_a_sent_message_is_on_disk_before_the_next_step(self):
        d, saved = "2009-12-22", []
        self.put(d, [entry(d, "06:00", 310)])
        local = D(2009, 12, 22, 13, 5)
        st.Run(CFG, local, local - datetime.timedelta(hours=7), {},
               lambda x: self.days.get(x, st.Day(x, [], [])), lambda *m: None, self.trips,
               FakePersonal(), lambda: False, save=lambda s: saved.append(json.dumps(s))).go()
        self.assertIn('"phone"', saved[0])

    def test_quiet_hours(self):
        d = "2009-12-22"
        self.put(d, [entry(d, "00:00", 400)])
        self.assertEqual(self.at(f"{d} 08:59"), [])
        self.assertEqual(self.at(f"{d} 21:00"), [])
        self.assertEqual(self.at(f"{d} 09:05"), ["Phone: 6h40 today"])

    def test_held_during_a_meeting_then_sent(self):
        d = "2009-12-22"
        self.put(d, [entry(d, "06:00", 310)])
        self.meeting = True
        self.assertEqual(self.at(f"{d} 13:05"), [])
        self.meeting = False
        self.assertEqual(self.at(f"{d} 13:35"), ["Phone: 5h10 today"])

    def test_a_failed_message_is_tried_again(self):
        d = "2009-12-22"
        self.put(d, [entry(d, "06:00", 310)])
        self.broken = True
        self.assertEqual(self.at(f"{d} 13:05"), [])
        self.broken = False
        self.assertEqual(self.at(f"{d} 13:35"), ["Phone: 5h10 today"])

    def test_flying_west_over_the_same_date_sends_nothing_twice(self):
        d = "2009-12-22"
        self.put(d, [entry(d, "06:00", 310)])
        self.at(f"{d} 13:05")
        self.assertEqual(self.at(f"{d} 09:05"), [])

    def test_computer_alone_over_the_total_while_the_phone_cannot_be_read(self):
        d = "2009-12-22"
        failed = st.PhoneUnavailable(st.Day(d, [], [mac(d, "04:00", 540)]), OSError("down"))
        with mock.patch.object(st.Run, "day", side_effect=failed):
            self.assertEqual(self.at(f"{d} 14:05"), ["Phone and computer: 9h today"])
        self.assertIn("No phone data yet today.", self.out[0][1])

    def test_switched_off(self):
        d = "2009-12-22"
        self.put(d, [entry(d, "06:00", 310)])
        self.settings = {"alerts_enabled": False, "detox_enabled": False}
        self.assertEqual(self.at(f"{d} 14:05"), [])


class Checkin(Case):
    def test_ahead(self):
        self.put("2009-12-20", [entry("2009-12-20", "09:00", 180), entry("2009-12-20", "20:00", 60)])
        self.put("2009-12-21", [entry("2009-12-21", "09:00", 80), entry("2009-12-21", "13:40", 20)])
        self.assertEqual(self.at("2009-12-21 14:05"), ["1h20 less than yesterday"])
        self.assertIn("by 14:00: 1h40, against 3h yesterday", self.out[0][1])
        self.assertEqual(self.at("2009-12-21 14:35"), [])

    def test_behind(self):
        self.put("2009-12-20", [entry("2009-12-20", "09:00", 60)])
        self.put("2009-12-21", [entry("2009-12-21", "12:20", 100)])
        self.assertEqual(self.at("2009-12-21 14:05"), ["40m more than yesterday"])

    def test_a_late_upload_does_not_look_like_less_phone_time(self):
        same = [("09:00", 60), ("11:00", 30), ("12:00", 60), ("13:10", 50)]
        self.put("2009-12-20", [entry("2009-12-20", t, m) for t, m in same])
        self.put("2009-12-21", [entry("2009-12-21", t, m) for t, m in same[:2]])
        self.assertEqual(self.at("2009-12-21 14:05"), [])
        self.assertEqual(self.at("2009-12-21 16:05"), ["Level with yesterday"])
        self.assertIn("by 11:30: 1h30, against 1h30", self.out[0][1])

    def test_mac_left_on_another_zone_compares_like_with_like(self):
        for d in ("2009-12-20", "2009-12-21"):
            self.put(d, [entry(d, "09:00", 60), entry(d, "19:00", 115)])
        local = D(2009, 12, 21, 14, 5)          # the phone's clock says 21:05
        run = st.Run(CFG, local, local, {}, self.days.get, lambda *m: self.out.append(m),
                     self.trips, FakePersonal(), lambda: False)
        run.today, run.state["sent"] = "2009-12-21", {}
        run.day = lambda d: self.days.get(d, st.Day(d, [], []))
        run.checkin()
        self.assertEqual(self.out[0][0], "Level with yesterday")
        self.assertIn("by 20:55", self.out[0][1])

    def test_skipped_when_the_phone_was_not_where_the_schedule_says(self):
        self.put("2009-12-20", [entry("2009-12-20", "09:00", 60)])
        self.put("2009-12-21", [entry("2009-12-20", "22:00", 60), entry("2009-12-21", "13:30", 30)])
        self.assertEqual(self.at("2009-12-21 14:05"), [])

    def test_only_in_the_afternoon(self):
        self.put("2009-12-20", [entry("2009-12-20", "09:00", 60)])
        self.put("2009-12-21", [entry("2009-12-21", "09:00", 100)])
        self.assertEqual(self.at("2009-12-21 13:35"), [])
        self.assertEqual(self.at("2009-12-21 18:05"), [])

    def test_none_on_a_travel_day_and_the_next_skips_over_it(self):
        self.trips = FakeTrips(travel={"2009-12-22"})
        self.put("2009-12-21", [entry("2009-12-21", "09:00", 120)])
        self.put("2009-12-22", [entry("2009-12-22", "09:00", 10)])
        self.put("2009-12-23", [entry("2009-12-23", "09:00", 30), entry("2009-12-23", "13:30", 30)])
        self.assertEqual(self.at("2009-12-22 14:05"), [])
        self.assertEqual(self.at("2009-12-23 14:05"), ["1h less than Monday"])

    def test_work_never_counts_and_maps_do_not_on_a_trip(self):
        d = "2009-12-21"
        day = st.Day(d, [entry(d, "09:00", 60), entry(d, "11:00", 30, "Maps", MAPS)],
                     [mac(d, "09:30", 120), mac(d, "13:00", 45, "YouTube")])
        self.assertEqual(st.detox_minutes(day, FakePersonal(), False), 135)
        self.assertEqual(st.detox_minutes(day, FakePersonal(), True), 105)


class Results(Case):
    def play(self, **mins):
        """Phone minutes for days in December, keyed d20=..., started on d20."""
        self.state.setdefault("detox_started", "2009-12-20")
        for k, m in mins.items():
            d = f"2009-12-{k[1:]}"
            self.put(d, [entry(d, "09:00", m)] if m else [])

    def at(self, stamp):
        # The phone has uploaded since midnight, unless a test says otherwise.
        self.days.setdefault(stamp[:10], st.Day(stamp[:10], [entry(stamp[:10], "00:05", 1)], []))
        return super().at(stamp)

    def test_yesterday_waits_until_the_phone_has_uploaded_today(self):
        self.play(d19=400, d20=170, d21=0)
        self.assertEqual(self.at("2009-12-21 09:05"), [])
        self.play(d20=420, d21=5)
        self.assertEqual(self.at("2009-12-21 10:05"), ["Yesterday: 7h"])

    def test_win_and_streak(self):
        self.play(d19=400, d20=300, d21=290)
        self.assertEqual(self.at("2009-12-21 09:05"), ["Yesterday was a win"])
        self.assertIn("5h of phone and personal computer time, 1h40 less than the day before. "
                      "Streak: 1 day.", self.out[0][1])
        self.assertEqual(self.at("2009-12-22 09:05"), ["Yesterday was a win"])
        self.assertIn("Streak: 2 days.", self.out[0][1])

    def test_loss_ends_the_streak(self):
        self.play(d19=400, d20=300, d21=310)
        self.at("2009-12-21 09:05")
        self.assertEqual(self.at("2009-12-22 09:05"), ["Yesterday: 5h10"])
        self.assertEqual(st.streak(self.state["results"]), 0)

    def test_under_the_floor_wins_whatever_the_day_before(self):
        self.play(d19=100, d20=179)
        self.at("2009-12-21 09:05")
        self.assertIn("1h19 more than the day before. Streak: 1 day. You stayed under 3h.",
                      self.out[0][1])

    def test_travel_day_holds_the_streak(self):
        self.play(d19=400, d20=300, d21=600, d22=290)
        self.trips = FakeTrips(travel={"2009-12-21"})
        self.at("2009-12-21 09:05")
        self.assertEqual(self.at("2009-12-22 09:05"), [])
        self.at("2009-12-23 09:05")
        self.assertIn("10m less than Sunday. Streak: 2 days.", self.out[0][1])

    def test_no_phone_data_is_no_win(self):
        self.play(d19=400, d20=300, d21=0, d22=290)
        self.assertEqual(self.at("2009-12-23 09:05"), ["Yesterday was a win"])
        self.assertIsNone(self.state["results"]["2009-12-21"]["win"])

    def test_days_with_only_the_limits_on_do_not_count(self):
        self.play(d19=400, d20=390, d21=380, d22=370)
        self.state.clear()
        self.settings = {"detox_enabled": False}
        self.at("2009-12-20 09:05")
        self.settings = {}
        self.assertEqual(self.at("2009-12-22 09:05"), [])
        self.assertEqual(self.at("2009-12-23 09:05"), ["Yesterday was a win"])
        self.assertIn("Streak: 1 day.", self.out[0][1])

    def test_nothing_before_the_first_day(self):
        self.put("2009-12-20", [entry("2009-12-20", "09:00", 300)])
        self.assertEqual(self.at("2009-12-21 09:05"), [])

    def test_days_slept_through_are_scored_not_announced(self):
        self.play(d19=400, d20=390, d21=380, d22=370)
        self.assertEqual(self.at("2009-12-23 09:05"), ["Yesterday was a win"])
        self.assertIn("Streak: 3 days.", self.out[0][1])

    def test_a_treat_after_every_third_win(self):
        self.settings = {"rewards": ["massage", "cinema"]}
        self.play(d19=400, d20=390, d21=380, d22=370)
        self.at("2009-12-22 09:05")
        self.assertNotIn("Treat", self.out[0][1])
        self.at("2009-12-23 09:05")
        self.assertIn("Treat earned: massage.", self.out[0][1])

    def test_a_treat_earned_on_an_unannounced_day_is_named_next_time(self):
        self.settings = {"rewards": ["massage", "cinema"]}
        self.play(d18=410, d19=400, d20=390, d21=380, d22=370)
        self.state["detox_started"] = "2009-12-19"
        self.at("2009-12-21 09:05")
        self.at("2009-12-23 09:05")
        self.assertIn("Treat earned: massage.", self.out[0][1])
        self.play(d23=360)
        self.at("2009-12-24 09:05")
        self.assertNotIn("Treat", self.out[0][1])

    def test_a_list_added_later_starts_with_the_next_treat(self):
        self.play(d19=400, d20=390, d21=380, d22=370, d23=360)
        self.at("2009-12-23 09:05")
        self.settings = {"rewards": ["massage", "cinema"]}
        self.at("2009-12-24 09:05")
        self.assertNotIn("Treat", self.out[0][1])

    def test_a_half_uploaded_day_waits_however_old_it_is(self):
        self.play(d19=400, d20=100, d21=0, d22=0)
        self.assertEqual(self.at("2009-12-22 09:05"), [])
        self.assertEqual(self.state["results"], {})
        self.play(d20=420, d22=5)
        self.at("2009-12-22 15:05")
        self.assertIs(self.state["results"]["2009-12-20"]["win"], False)


class TripDays(unittest.TestCase):
    def test_moves_and_zone_changes_are_travel_days(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json") as f:
            json.dump({"trips": [{"start_date": "2009-12-15", "end_date": "2010-01-18", "legs": [
                {"start_date": "2009-12-17", "end_date": "2009-12-22"},
                {"start_date": "2009-12-22", "destination": "open"}]},
                {"title": "no dates"}]}, f)
            f.flush()
            z = {"2010-02-01": "Europe/Lisbon", "2010-02-02": "Europe/Lisbon", "2010-02-03": "Europe/Paris"}
            with mock.patch.object(st.zones, "day_zones", side_effect=lambda c, a, b: {
                    k: v for k, v in z.items() if a <= k <= b} or {a: "Asia/Jakarta"}):
                t = st.Trips({"trips_file": f.name})
                got = [t.travel_day(d) for d in
                       ("2009-12-20", "2009-12-22", "2009-12-23", "2010-02-01", "2010-02-02")]
                self.assertEqual(got, [False, True, False, False, True])
                z.update({"2010-02-04": "Europe/Paris"})
                self.assertFalse(t.travel_day("2010-02-03"))
                self.assertTrue(t.on_trip("2009-12-20"))
                self.assertFalse(t.on_trip("2010-02-01"))


class CurrentSession(unittest.TestCase):
    def test_written_by_the_tracker_and_read_while_recent(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(tracker, "CURRENT_FILE", os.path.join(tmp, "c.json")):
            now = D(2009, 12, 22, 5, 0)
            a = tracker.ActivityState(source="app", app="Code", window="w", url=None, key="app:code")
            tracker.write_current(a, now - datetime.timedelta(minutes=30), now)
            self.assertEqual(os.stat(tracker.CURRENT_FILE).st_mode & 0o777, 0o600)
            self.assertEqual(st.current_session(now)[0]["seconds"], 1800)
            self.assertEqual(st.current_session(now + datetime.timedelta(minutes=6)), [])
            tracker.clear_current()
            self.assertEqual(st.current_session(now), [])


class BadTripsFile(Case):
    def test_stops_detox_mode_and_not_the_limits(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json") as f:
            f.write("{")
            f.flush()
            self.trips = st.Trips({"trips_file": f.name})
            self.put("2009-12-21", [entry("2009-12-21", "09:00", 60)])
            self.put("2009-12-22", [entry("2009-12-22", "07:00", 420)])
            self.state["detox_started"] = "2009-12-21"
            self.assertEqual(self.at("2009-12-22 14:05"), ["Phone: 7h today"])
            self.assertEqual(self.state["results"], {})


class PersonalTime(unittest.TestCase):
    def test_a_context_app_is_filed_with_the_work_around_it(self):
        d = "2009-12-22"
        mappings = {"app:notes": {"project": 1, "activity": 1}, "app:code": {"project": 2, "activity": 2}}
        config = {"default_project_id": 1, "default_activity_id": 1,
                  "context_keys": {"app:notes": {"customers": [20]}}}
        projects = [{"id": 1, "customer": 10, "parentTitle": "Life"},
                    {"id": 2, "customer": 20, "parentTitle": "Client"}]
        with mock.patch.object(st.common, "load_project_mappings", return_value=mappings), \
                mock.patch.object(st.common, "list_kimai_projects", return_value=projects):
            p = st.Personal(config, ["Life"])
        self.assertEqual(p.entries([mac(d, "09:00", 60, "Notes"), mac(d, "10:00", 30)]), [])
        self.assertEqual(len(p.entries([mac(d, "09:00", 60, "Notes")])), 1)


class FetchDay(unittest.TestCase):
    def test_the_mac_can_file_the_start_of_the_day_under_the_day_before(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(st.common, "LOGS_DIR", tmp), \
                mock.patch.object(st.android_sync, "fetch_rows", return_value=[]):
            with open(os.path.join(tmp, "2009-12-21.json"), "w") as f:
                json.dump([mac("2009-12-22", "02:00", 45)], f)
            self.assertEqual(st.fetch_day(CFG, "2009-12-22", D(2009, 12, 30)).computer_minutes(), 45)

    def test_computer_time_survives_a_phone_outage(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(st.common, "LOGS_DIR", tmp), \
                mock.patch.object(st.android_sync, "fetch_rows", side_effect=OSError("down")):
            with open(os.path.join(tmp, "2009-12-22.json"), "w") as f:
                json.dump([mac("2009-12-22", "10:00", 90)], f)
            with self.assertRaises(st.PhoneUnavailable) as got:
                st.fetch_day(CFG, "2009-12-22", D(2009, 12, 30))
            self.assertEqual(got.exception.day.computer_minutes(), 90)

    def test_a_session_over_midnight_is_shared_between_its_days(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(st.common, "LOGS_DIR", tmp), \
                mock.patch.object(st.android_sync, "fetch_rows", return_value=[]):
            with open(os.path.join(tmp, "2009-12-22.json"), "w") as f:
                json.dump([mac("2009-12-21", "22:00", 210)], f)
            now = D(2009, 12, 30)
            got = [st.fetch_day(CFG, d, now).computer_minutes() for d in ("2009-12-21", "2009-12-22")]
            self.assertEqual(got, [120, 90])


if __name__ == "__main__":
    unittest.main()
