import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from app.fire_events import FireEvent
from app.incident_registry import list_incidents, register_event, review_incident
from tests.test_fire_events import example_geometry


class IncidentRegistryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "monitoring.sqlite3"
        self.event = FireEvent(123, "Incêndio", "Ativo", "2026-11-20", "2026-11-22",
                               2.5, "Município", "TO", "2026-11-22T12:00:00",
                               example_geometry())
        self.source_time = datetime(2026, 11, 22, 12, tzinfo=timezone.utc)

    def test_register_requires_human_review_and_survives_restart(self):
        self.assertEqual(list_incidents(self.path), ())
        self.assertFalse(self.path.exists())
        pending = register_event(self.path, self.event, self.source_time)
        self.assertEqual(pending.status, "pending")
        self.assertEqual((pending.latitude, pending.longitude), (-9.5, -49.5))
        self.assertEqual(list_incidents(self.path)[0], pending)
        with self.assertRaisesRegex(ValueError, "já foi cadastrado"):
            register_event(self.path, self.event, self.source_time)

    def test_review_requires_reason_and_radius_and_cannot_be_repeated(self):
        pending = register_event(self.path, self.event, self.source_time)
        with self.assertRaisesRegex(ValueError, "responsável"):
            review_incident(self.path, pending.incident_id, "validated", "", "vistoriado", 10)
        with self.assertRaisesRegex(ValueError, "raio"):
            review_incident(self.path, pending.incident_id, "validated", "Operador", "vistoriado")
        self.assertEqual(list_incidents(self.path)[0].status, "pending")
        reviewed = review_incident(self.path, pending.incident_id, "validated",
                                   "Operador", "Relato recebido", 10)
        self.assertEqual(reviewed.status, "validated")
        self.assertEqual(reviewed.radius_km, 10)
        self.assertEqual(reviewed.reviewer, "Operador")
        self.assertIsNotNone(reviewed.reviewed_at)
        with self.assertRaisesRegex(ValueError, "já analisada"):
            review_incident(self.path, pending.incident_id, "rejected",
                            "Outro", "alteração indevida")
        self.assertEqual(list_incidents(self.path)[0], reviewed)

    def test_rejection_has_no_alert_radius(self):
        pending = register_event(self.path, self.event, self.source_time)
        rejected = review_incident(self.path, pending.incident_id, "rejected",
                                   "Operador", "Sem evidência suficiente")
        self.assertEqual(rejected.status, "rejected")
        self.assertIsNone(rejected.radius_km)


if __name__ == "__main__":
    unittest.main()
