import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch
import send_alert


class ControllerTests(unittest.TestCase):
    def run_controller(self, answers, token="test-token", failure=None):
        with patch("builtins.input", side_effect=answers), patch(
            "send_alert.getpass", return_value=token
        ), patch("send_alert.send_alert_message", return_value="message-1", side_effect=failure) as send, redirect_stdout(io.StringIO()):
            result = send_alert.main()
            return result, send

    def test_population_send_uses_shared_sender(self):
        result, send = self.run_controller(["1", "alto", "Teste", "ENVIAR"])
        self.assertEqual(result, 0)
        send.assert_called_once_with("test-token", {
            "tipo_alerta": "populacao", "nivel_perigo": "alto", "instrucao": "Teste"
        })

    def test_services_send_has_coordinates(self):
        result, send = self.run_controller(["2", "alto", "Resgate", "-23.55, -46.63", "ENVIAR"])
        self.assertEqual(result, 0)
        self.assertEqual(send.call_args.args[1]["coordenadas"], "-23.55, -46.63")

    def test_cancel_does_not_send(self):
        result, send = self.run_controller(["1", "alto", "Teste", "CANCELAR"])
        self.assertEqual(result, 0)
        send.assert_not_called()

    def test_empty_token_does_not_send(self):
        result, send = self.run_controller(["1", "alto", "Teste"], token=" ")
        self.assertEqual(result, 1)
        send.assert_not_called()

    def test_invalid_coordinates_do_not_send(self):
        result, send = self.run_controller(["2", "alto", "Teste", "91, 0"])
        self.assertEqual(result, 1)
        send.assert_not_called()

    def test_send_failure_returns_nonzero(self):
        result, _ = self.run_controller(["1", "alto", "Teste", "ENVIAR"], failure=RuntimeError("Offline"))
        self.assertEqual(result, 1)
