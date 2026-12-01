import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from app.fire_data import FireDetection, FirePoint, FireSummary, NasaComparison
from app.monitoring_store import (load_fire_events, load_region_weather, load_snapshot,
                                  list_monitoring_history, mark_monitoring_synced,
                                  save_comparison, save_summary)


class MonitoringStoreTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "monitoring.sqlite3"
        self.now = datetime(2026, 11, 21, 12, tzinfo=timezone.utc)
        self.point = FirePoint(-3.0, -52.0, self.now)
        self.summary = FireSummary(1, 2, {"Norte": 2}, self.now, (self.point,),
                                   (FireDetection(self.now, "Norte", "PA", "AQUA", -3.0, -52.0),
                                    FireDetection(self.now, "Norte", "PA", "TERRA", None, None)))

    def test_round_trip_and_nasa_status(self):
        self.assertIsNone(load_snapshot(self.path))
        self.assertFalse(self.path.exists())
        snapshot_id = save_summary(self.path, self.summary)
        pending = load_snapshot(self.path)
        self.assertEqual(pending.summary, self.summary)
        self.assertIsNone(pending.comparison)
        comparison = NasaComparison(1, (self.point,), 4)
        save_comparison(self.path, snapshot_id, comparison)
        restored = load_snapshot(self.path)
        self.assertEqual(restored.comparison, comparison)
        self.assertIsNone(restored.nasa_error)

    def test_reading_older_database_does_not_write_schema(self):
        with closing(sqlite3.connect(self.path)) as connection:
            connection.execute("CREATE TABLE older_cache (id INTEGER)")
        self.assertIsNone(load_fire_events(self.path))
        self.assertIsNone(load_region_weather(self.path, "Norte"))
        with closing(sqlite3.connect(self.path)) as connection:
            tables = {row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'")}
            version = connection.execute("PRAGMA user_version").fetchone()[0]
        self.assertEqual(tables, {"older_cache"})
        self.assertEqual(version, 0)

    def test_new_summary_replaces_old_comparison_and_rejects_stale_write(self):
        old_id = save_summary(self.path, self.summary)
        save_comparison(self.path, old_id, NasaComparison(1, (self.point,), 4))
        new_summary = FireSummary(0, 0, {"Norte": 0}, self.now)
        new_id = save_summary(self.path, new_summary)
        with self.assertRaisesRegex(ValueError, "substituída"):
            save_comparison(self.path, old_id, NasaComparison(1, (self.point,), 4))
        save_comparison(self.path, new_id, None, "rede indisponível")
        restored = load_snapshot(self.path)
        self.assertEqual(restored.summary, new_summary)
        self.assertIsNone(restored.comparison)
        self.assertEqual(restored.nasa_error, "rede indisponível")
        history = list_monitoring_history(self.path)
        self.assertEqual(len(history), 2)
        self.assertEqual({item.snapshot_id for item in history}, {old_id, new_id})
        self.assertEqual(next(item for item in history if item.snapshot_id == new_id).nasa_status,
                         "unavailable")
        self.assertEqual([item.snapshot_id for item in
                          list_monitoring_history(self.path, unsynced_only=True)], [new_id, old_id])
        mark_monitoring_synced(self.path, next(item for item in history if item.snapshot_id == old_id))
        self.assertEqual([item.snapshot_id for item in
                          list_monitoring_history(self.path, unsynced_only=True)], [new_id])

    def test_failed_replace_rolls_back_previous_snapshot(self):
        save_summary(self.path, self.summary)
        invalid = FireSummary(3, 3, {"Norte": 3}, self.now, (), self.summary.detections)
        # Falha controlada após iniciar a substituição das linhas antigas.
        with closing(sqlite3.connect(self.path)) as connection:
            with connection:
                connection.execute("""CREATE TRIGGER reject_insert BEFORE INSERT ON monitoring_detections
                                  WHEN NEW.position = 1 BEGIN SELECT RAISE(ABORT, 'teste'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            save_summary(self.path, invalid)
        self.assertEqual(load_snapshot(self.path).summary, self.summary)
        self.assertEqual(len(list_monitoring_history(self.path)), 1)

    def test_changed_comparison_invalidates_synced_state_and_stale_ack(self):
        snapshot_id = save_summary(self.path, self.summary)
        save_comparison(self.path, snapshot_id, NasaComparison(1, (self.point,), 4))
        original = list_monitoring_history(self.path)[0]
        mark_monitoring_synced(self.path, original)
        self.assertFalse(list_monitoring_history(self.path, unsynced_only=True))
        save_comparison(self.path, snapshot_id, NasaComparison(2, (self.point,), 5))
        with self.assertRaisesRegex(ValueError, "alterada"):
            mark_monitoring_synced(self.path, original)
        self.assertEqual(len(list_monitoring_history(self.path, unsynced_only=True)), 1)


if __name__ == "__main__":
    unittest.main()
