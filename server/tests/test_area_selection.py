import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.area_selection import select_devices_in_area
from app.fire_events import FireEvent
from app.incident_registry import register_event, review_incident
from tests.test_fire_events import example_geometry


class AreaSelectionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "monitoring.sqlite3"
        event = FireEvent(7, "Incêndio", "Ativo", "", "", 1.0, "Município", "TO",
                          None, example_geometry())
        pending = register_event(path, event, datetime.now(timezone.utc))
        self.incident = review_incident(path, pending.incident_id, "validated",
                                        "Operador", "Conferência manual", 10)
        self.now = datetime(2026, 11, 27, 12, tzinfo=timezone.utc)

    def device(self, key, lat=None, lon=None, accuracy=100, age_hours=1, profile="populacao"):
        item = {"id": key, "profile": profile}
        if lat is not None:
            item.update(latitude=str(lat), longitude=str(lon),
                        location_accuracy_meters=str(accuracy),
                        location_captured_at=(self.now-timedelta(hours=age_hours)).isoformat())
        return item

    def test_suggests_only_recent_precise_devices_certainly_inside_radius(self):
        devices = [
            self.device("perto", -9.51, -49.51),
            self.device("sem-posicao"),
            self.device("antigo", -9.51, -49.51, age_hours=25),
            self.device("impreciso", -9.51, -49.51, accuracy=1500),
            self.device("fora", -9.7, -49.5),
            self.device("outro-perfil", -9.51, -49.51, profile="servicos"),
        ]
        result = select_devices_in_area(devices, self.incident, "populacao", self.now)
        self.assertEqual(result.device_ids, ("perto",))
        self.assertEqual((result.missing_location, result.stale_location,
                          result.imprecise_location, result.outside_area, result.other_profile),
                         (1, 1, 1, 1, 1))

    def test_rejects_future_position_and_requires_validated_incident(self):
        future = self.device("futuro", -9.51, -49.51, age_hours=-2)
        nan_accuracy = self.device("nan", -9.51, -49.51, accuracy=float("nan"))
        naive_time = self.device("sem-fuso", -9.51, -49.51)
        naive_time["location_captured_at"] = "2026-11-27T11:00:00"
        result = select_devices_in_area([future, nan_accuracy, naive_time],
                                        self.incident, "populacao", self.now)
        self.assertEqual(result.device_ids, ())
        self.assertEqual(result.stale_location, 1)
        self.assertEqual(result.missing_location, 2)
        from dataclasses import replace
        with self.assertRaisesRegex(ValueError, "validada"):
            select_devices_in_area([], replace(self.incident, status="pending"),
                                   "populacao", self.now)


if __name__ == "__main__":
    unittest.main()
