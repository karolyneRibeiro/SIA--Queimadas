import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from app.alert_history import AlertDispatchRecord
from app.alert_receipts import fetch_alert_receipts


class AlertReceiptTests(unittest.TestCase):
    def test_only_matching_installation_is_counted(self):
        base = (datetime.now(timezone.utc), "CEL-01", "Um", "populacao", "alto", "Saia", "", True)
        matching = AlertDispatchRecord(*base, "a" * 32, "uid-1")
        mismatching = AlertDispatchRecord(*base, "b" * 32, "uid-2")
        client = MagicMock()
        client.collection.return_value.document.return_value.get.side_effect = [
            MagicMock(exists=True, to_dict=lambda: {"uid": "uid-1", "status": "acknowledged"}),
            MagicMock(exists=True, to_dict=lambda: {"uid": "other", "status": "acknowledged"}),
        ]
        with patch("app.alert_receipts.init_firebase", return_value=True), \
             patch("firebase_admin.firestore.client", return_value=client):
            self.assertEqual(fetch_alert_receipts([matching, mismatching]), {"a" * 32: "acknowledged"})
