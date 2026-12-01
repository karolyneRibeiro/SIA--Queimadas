import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from app.automatic_alerts import (dispatch_planned_alerts, match_distinct_sensors,
                                  plan_alerts)
from app.recent_fire_data import RecentFireObservation


class AutomaticAlertTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 11, 30, 18, tzinfo=timezone.utc)
        self.inpe = RecentFireObservation("inpe_10min", "GOES-19", self.now,
                                          -3.0, -52.0)
        self.nasa = RecentFireObservation("nasa_viirs", "N20", self.now,
                                          -3.01, -52.0, "n")

    def test_only_distinct_recent_sensors_match(self):
        self.assertEqual(len(match_distinct_sensors((self.inpe,), (self.nasa,), self.now)), 1)
        same_sensor = RecentFireObservation("inpe_10min", "NOAA-20", self.now,
                                             -3.0, -52.0)
        self.assertEqual(match_distinct_sensors((same_sensor,), (self.nasa,), self.now), ())
        low_confidence = RecentFireObservation("nasa_viirs", "N20", self.now,
                                                -3.01, -52.0, "l")
        self.assertEqual(match_distinct_sensors((self.inpe,), (low_confidence,), self.now), ())
        late = RecentFireObservation("nasa_viirs", "N20", self.now - timedelta(hours=1),
                                     -3.01, -52.0, "n")
        self.assertEqual(match_distinct_sensors((self.inpe,), (late,), self.now), ())

    def test_only_fresh_accurate_cloud_devices_inside_radius(self):
        focus = match_distinct_sensors((self.inpe,), (self.nasa,), self.now)
        device = {"id": "A", "name": "Teste", "profile": "populacao", "cloud_uid": "uid",
                  "auto_alert_opt_in": "true",
                  "token": "fake", "latitude": "-3.01", "longitude": "-52.0",
                  "location_accuracy_meters": "50",
                  "location_captured_at": self.now.isoformat()}
        self.assertEqual(len(plan_alerts(focus, [device], self.now)), 1)
        self.assertEqual(plan_alerts(focus, [{**device, "auto_alert_opt_in": "false"}],
                                     self.now), ())
        stale = {**device, "location_captured_at": (
            self.now - timedelta(minutes=31)).isoformat()}
        self.assertEqual(plan_alerts(focus, [stale], self.now), ())
        imprecise = {**device, "location_accuracy_meters": "1001"}
        self.assertEqual(plan_alerts(focus, [imprecise], self.now), ())

    def test_dispatch_is_reserved_before_send_and_not_repeated(self):
        focus = match_distinct_sensors((self.inpe,), (self.nasa,), self.now)
        device = {"id": "A", "name": "Teste", "profile": "populacao", "cloud_uid": "uid",
                  "auto_alert_opt_in": "true",
                  "token": "fake", "latitude": "-3.01", "longitude": "-52.0",
                  "location_accuracy_meters": "50",
                  "location_captured_at": self.now.isoformat()}
        planned = plan_alerts(focus, [device], self.now)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "monitoring.sqlite3"
            history = Path(folder) / "history.sqlite3"
            with patch("app.automatic_alerts.send_alert_message", return_value="message-id") as send:
                self.assertEqual(dispatch_planned_alerts(path, planned, self.now, history), (1, 1))
                self.assertEqual(dispatch_planned_alerts(path, planned, self.now, history), (0, 0))
            self.assertEqual(send.call_count, 1)
            with closing(sqlite3.connect(path)) as db:
                status = db.execute("SELECT status FROM automatic_alert_attempts").fetchone()[0]
            self.assertEqual(status, "accepted")
            with closing(sqlite3.connect(history)) as db:
                row = db.execute("SELECT accepted, receipt_id FROM alert_dispatches").fetchone()
            self.assertEqual(row[0], 1)
            self.assertEqual(len(row[1]), 32)


if __name__ == "__main__":
    unittest.main()
