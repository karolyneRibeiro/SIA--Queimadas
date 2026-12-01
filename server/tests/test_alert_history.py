import tempfile
import unittest
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from app.alert_history import list_dispatch_results, save_dispatch_results


class AlertHistoryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "alert_history.sqlite3"
        self.payload = {"tipo_alerta": "servicos", "nivel_perigo": "alto",
                        "instrucao": "Afastar-se", "coordenadas": "-23.5, -46.6"}
        self.recipients = [
            {"id": "CEL-01", "name": "Equipe A", "token": "token-secreto-1"},
            {"id": "CEL-02", "name": "Equipe B", "token": "token-secreto-2"},
        ]

    def test_persists_each_outcome_without_fcm_tokens(self):
        self.assertEqual(list_dispatch_results(self.path), ([], 0))
        self.assertFalse(self.path.exists())
        sent_at = datetime(2026, 11, 21, 12, tzinfo=timezone.utc)
        save_dispatch_results(self.path, self.payload, self.recipients,
                              [("CEL-01", "Aceito pelo FCM: abc"),
                               ("CEL-02", "Falha: conexão indisponível")], sent_at)
        first_page, count = list_dispatch_results(self.path, limit=1)
        second_page, _ = list_dispatch_results(self.path, limit=1, offset=1)
        self.assertEqual(count, 2)
        self.assertEqual(first_page[0].recipient_id, "CEL-02")
        self.assertFalse(first_page[0].accepted)
        self.assertTrue(second_page[0].accepted)
        self.assertEqual(second_page[0].instruction, "Afastar-se")
        self.assertEqual(second_page[0].coordinates, "-23.5, -46.6")
        self.assertEqual(second_page[0].sent_at, sent_at)
        self.assertNotIn(b"token-secreto", self.path.read_bytes())

    def test_mismatched_results_do_not_write_partial_history(self):
        with self.assertRaisesRegex(ValueError, "não correspondem"):
            save_dispatch_results(self.path, self.payload, self.recipients,
                                  [("CEL-02", "Aceito pelo FCM: abc")])
        self.assertFalse(self.path.exists())

    def test_connection_closes_after_read_and_write(self):
        save_dispatch_results(self.path, self.payload, self.recipients,
                              [("CEL-01", "Aceito pelo FCM: abc"),
                               ("CEL-02", "Falha: rede")])
        list_dispatch_results(self.path)
        self.path.unlink()
        self.assertFalse(self.path.exists())

    def test_receipt_identity_is_per_recipient_and_old_history_is_readable(self):
        self.recipients[0]["cloud_uid"] = "firebase-uid-1"
        self.recipients[1]["cloud_uid"] = "firebase-uid-2"
        save_dispatch_results(self.path, self.payload, self.recipients,
                              [("CEL-01", "Aceito pelo FCM: abc"),
                               ("CEL-02", "Falha: rede")],
                              receipt_ids={"CEL-01": "a" * 32, "CEL-02": "b" * 32})
        records, _ = list_dispatch_results(self.path)
        self.assertEqual(records[1].receipt_id, "a" * 32)
        self.assertEqual(records[1].cloud_uid, "firebase-uid-1")
        self.assertEqual(records[0].receipt_id, "")
        self.assertNotIn(b"token-secreto", self.path.read_bytes())

        old_path = self.path.with_name("old.sqlite3")
        with closing(sqlite3.connect(old_path)) as connection, connection:
            connection.execute("""CREATE TABLE alert_dispatches (
                id INTEGER PRIMARY KEY, batch_id TEXT, sent_at TEXT, recipient_id TEXT,
                recipient_name TEXT, alert_type TEXT, danger_level TEXT, instruction TEXT,
                coordinates TEXT, accepted INTEGER)""")
            connection.execute("""INSERT INTO alert_dispatches (batch_id, sent_at, recipient_id,
                recipient_name, alert_type, danger_level, instruction, coordinates, accepted)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                ("batch", datetime.now(timezone.utc).isoformat(), "OLD", "Antigo",
                 "populacao", "alto", "Saia", "", 1))
        self.assertEqual(list_dispatch_results(old_path)[0][0].receipt_id, "")
        save_dispatch_results(old_path, self.payload, self.recipients,
                              [("CEL-01", "Falha: rede"), ("CEL-02", "Falha: rede")])
        self.assertEqual(list_dispatch_results(old_path)[1], 3)


if __name__ == "__main__":
    unittest.main()
