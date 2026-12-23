"""Capture across sleep: maintenance wakes are not work, a real return is."""
import datetime as real
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import common
import tracker


class Done(BaseException):
    """Raised by the fake clock when the script of events runs out."""


class Machine:
    """A Mac whose wall clock runs through sleep and whose idle counter doesn't."""

    def __init__(self, script):
        self.wall = real.datetime(2026, 3, 2, 9, 0, 0)
        self.mono = 1000.0
        self.last_input = 1000.0
        self.steps = self.play(script)

    def play(self, script):
        for kind, seconds in script:
            if kind == "keypress":
                self.mono += 0.5
                self.wall += real.timedelta(seconds=0.5)
                self.last_input = self.mono
                continue
            if kind in ("asleep", "stalled"):
                self.wall += real.timedelta(seconds=seconds)
                if kind == "stalled":
                    self.mono += seconds
                continue
            for _ in range(0, seconds, tracker.POLL_INTERVAL):
                self.wall += real.timedelta(seconds=tracker.POLL_INTERVAL)
                self.mono += tracker.POLL_INTERVAL
                if kind == "typing":
                    self.last_input = self.mono
                yield

    def sleep(self, _):
        try:
            next(self.steps)
        except StopIteration:
            raise Done


def logged(script, app="iTerm2", source="terminal"):
    """Run the capture loop over the script; return each logged span's seconds."""
    mac = Machine(script)

    class FakeDatetime(real.datetime):
        @classmethod
        def utcnow(cls):
            return mac.wall

    class FakeDate(real.date):
        @classmethod
        def today(cls):
            return mac.wall.date()

    fake_dt = types.SimpleNamespace(datetime=FakeDatetime, date=FakeDate,
                                    timedelta=real.timedelta, time=real.time,
                                    timezone=real.timezone)
    fake_time = types.SimpleNamespace(sleep=mac.sleep)
    activity = tracker.ActivityState(source=source, app=app, window="",
                                     url=None, key="work")
    spans = []

    def append(path, act, start, end, minimum):
        spans.append((end - start).total_seconds())

    with tempfile.TemporaryDirectory() as logs, \
            mock.patch.multiple(tracker, LOGS_DIR=logs, datetime=fake_dt,
                                time=fake_time,
                                awake_clock=lambda: mac.mono, append_activity=append,
                                classify_frontmost=lambda c: activity,
                                write_current=lambda *a: None,
                                clear_current=lambda: None,
                                sent_state_is_legacy=lambda: False,
                                load_sent_state=dict), \
            mock.patch.multiple(common, load_config=dict,
                                check_kimai_timezone=lambda c: None,
                                get_idle_seconds=lambda: mac.mono - mac.last_input), \
            mock.patch.object(tracker.signal, "signal"), \
            mock.patch.object(tracker.Tracker, "_send_missed_days"), \
            mock.patch.object(tracker.Tracker, "_has_kimai_active_timer",
                              return_value=False):
        t = tracker.Tracker()
        try:
            t.run()
        except Done:
            t._flush_current(mac.wall)
    return spans


class SleepWakes(unittest.TestCase):
    def test_maintenance_wakes_are_not_logged(self):
        night = [("typing", 600)] + [("asleep", 900), ("untouched", 44)] * 10
        spans = logged(night)
        self.assertEqual(len(spans), 1)
        self.assertAlmostEqual(spans[0], 600, delta=4)

    def test_capture_resumes_when_the_user_returns(self):
        spans = logged([("typing", 600), ("asleep", 900), ("untouched", 44),
                        ("asleep", 900), ("untouched", 10), ("typing", 300)])
        self.assertEqual(len(spans), 2)
        self.assertAlmostEqual(spans[1], 300, delta=6)

    def test_reading_after_the_return_still_counts(self):
        spans = logged([("typing", 60), ("asleep", 900), ("typing", 10),
                        ("untouched", 300)])
        self.assertAlmostEqual(spans[1], 310, delta=6)

    def test_short_sleeps_between_wakes_are_not_logged(self):
        spans = logged([("typing", 600), ("asleep", 900), ("untouched", 44),
                        ("asleep", 50), ("untouched", 44), ("asleep", 50),
                        ("untouched", 44)])
        self.assertEqual(len(spans), 1)

    def test_the_keypress_that_wakes_the_mac_counts(self):
        spans = logged([("typing", 60), ("asleep", 900), ("keypress", 0),
                        ("untouched", 400)], app="zoom.us", source="app")
        self.assertEqual(len(spans), 2)
        self.assertAlmostEqual(spans[1], 400, delta=6)

    def test_a_slow_send_does_not_wait_for_input(self):
        """The machine stayed awake, so a call with no input keeps counting."""
        spans = logged([("typing", 60), ("stalled", 120), ("untouched", 300)],
                       app="zoom.us", source="app")
        self.assertAlmostEqual(spans[1], 300, delta=6)


if __name__ == "__main__":
    unittest.main()
