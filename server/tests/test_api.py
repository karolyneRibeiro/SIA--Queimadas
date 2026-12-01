import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app
from app.config import settings

PAYLOAD = {
    "alert_type": "populacao", "danger_level": "alto",
    "instruction": "Teste", "registration_token": "test-token",
}


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.init = patch("app.main.init_firebase", return_value=False)
        self.init.start()
        self.key = patch.object(settings, "api_key", "test-key")
        self.key.start()
        self.sender = patch("app.main.send_alert_message", return_value="message-1")
        self.send = self.sender.start()
        self.client = TestClient(app)
        self.client.__enter__()
        self.addCleanup(self.init.stop)
        self.addCleanup(self.key.stop)
        self.addCleanup(self.sender.stop)
        self.addCleanup(self.client.__exit__, None, None, None)

    def post(self, payload):
        return self.client.post("/api/alerts", json=payload, headers={"X-API-Key": "test-key"})

    def test_health_works_without_firebase(self):
        self.assertFalse(self.client.get("/health").json()["firebase_ready"])

    def test_missing_key_rejected_without_send(self):
        self.assertEqual(self.client.post("/api/alerts", json=PAYLOAD).status_code, 401)
        self.send.assert_not_called()

    def test_wrong_key_rejected(self):
        response = self.client.post("/api/alerts", json=PAYLOAD, headers={"X-API-Key": "wrong"})
        self.assertEqual(response.status_code, 401)
        self.send.assert_not_called()

    def test_unconfigured_api_disabled(self):
        with patch.object(settings, "api_key", ""):
            self.assertEqual(self.post(PAYLOAD).status_code, 503)
        self.send.assert_not_called()

    def test_valid_alert(self):
        response = self.post(PAYLOAD)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["message_id"], "message-1")
        self.send.assert_called_once()

    def test_services_require_valid_coordinates(self):
        for coordinates in [None, "", "91, 0", "nan, 0", "0, inf", "0, -181"]:
            with self.subTest(coordinates=coordinates):
                response = self.post({**PAYLOAD, "alert_type": "servicos", "coordinates": coordinates})
                self.assertEqual(response.status_code, 422)
        self.send.assert_not_called()

    def test_empty_instruction_rejected(self):
        self.assertEqual(self.post({**PAYLOAD, "instruction": " "}).status_code, 422)
        self.send.assert_not_called()

    def test_firebase_failure_reported(self):
        self.send.side_effect = RuntimeError("Firebase indisponível")
        self.assertEqual(self.post(PAYLOAD).status_code, 503)
