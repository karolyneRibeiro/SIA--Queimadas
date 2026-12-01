import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from app.cloud_monitoring import sync_monitoring_history
from app.fire_data import FireSummary
from app.monitoring_store import (list_monitoring_history, save_comparison,
                                  save_summary)


class CloudMonitoringTests(unittest.TestCase):
    def test_failed_upload_remains_pending_and_retry_marks_only_after_success(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "monitoring.sqlite3"
            now = datetime(2026, 11, 27, 12, tzinfo=timezone.utc)
            snapshot_id = save_summary(path, FireSummary(12, 45, {"Norte": 45}, now))
            self.assertEqual(list_monitoring_history(path, unsynced_only=True), ())
            save_comparison(path, snapshot_id, None, "fonte indisponível")

            def unavailable(_):
                raise OSError("sem conexão")

            with self.assertRaisesRegex(OSError, "sem conexão"):
                sync_monitoring_history(path, unavailable)
            self.assertEqual(len(list_monitoring_history(path, unsynced_only=True)), 1)
            uploaded = []
            self.assertEqual(sync_monitoring_history(path, uploaded.append), 1)
            self.assertEqual(uploaded[0].snapshot_id, snapshot_id)
            self.assertEqual(uploaded[0].last_24h, 12)
            self.assertEqual(sync_monitoring_history(path, uploaded.append), 0)
            self.assertEqual(len(uploaded), 1)


if __name__ == "__main__":
    unittest.main()
