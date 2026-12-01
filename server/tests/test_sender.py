import unittest
from unittest.mock import patch
from app.alerts import send_alert_message


class SenderTests(unittest.TestCase):
    def test_high_priority_data_only_and_short_ttl(self):
        payload = {"tipo_alerta": "populacao", "nivel_perigo": "alto", "instrucao": "Teste"}
        with patch("app.alerts.init_firebase", return_value=True), patch(
            "app.alerts.messaging.send", return_value="message-1"
        ) as send:
            self.assertEqual(send_alert_message(" token ", payload), "message-1")
            message = send.call_args.args[0]
            self.assertEqual(message.token, "token")
            self.assertEqual(message.data, payload)
            self.assertIsNone(message.notification)
            self.assertEqual(message.android.priority, "high")
            self.assertEqual(message.android.ttl.total_seconds(), 60)

    def test_whitespace_token_rejected_before_firebase(self):
        with patch("app.alerts.init_firebase") as init:
            with self.assertRaises(ValueError):
                send_alert_message(" ", {})
            init.assert_not_called()

    def test_missing_firebase_raises_without_send(self):
        with patch("app.alerts.init_firebase", return_value=False), patch("app.alerts.messaging.send") as send:
            with self.assertRaises(RuntimeError):
                send_alert_message("test-token", {})
            send.assert_not_called()
