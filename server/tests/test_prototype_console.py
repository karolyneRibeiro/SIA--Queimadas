import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import prototype_console as console


class PrototypeConsoleTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "devices.json"

    def run_menu(self, answers, tokens=(), sends=None):
        with (
            patch("builtins.input", side_effect=answers),
            patch("prototype_console.getpass", side_effect=tokens),
            patch("prototype_console.send_alert_message", side_effect=sends or ["message-1"] * 5) as sender,
            redirect_stdout(io.StringIO()) as output,
        ):
            status = console.main(self.path)
        return status, output.getvalue(), sender

    def test_register_persists_identity_group_and_hidden_token(self):
        status, output, sender = self.run_menu(
            ["1", "CEL-01", "Celular de teste", "1", "Bairro Centro", "2", "0"],
            tokens=["secret-token"],
        )
        self.assertEqual(status, 0)
        self.assertIn("CEL-01 | Celular de teste | populacao | grupo: Bairro Centro", output)
        self.assertNotIn("secret-token", output)
        self.assertEqual(console.load_devices(self.path)[0]["token"], "secret-token")
        sender.assert_not_called()

    def test_selection_sends_only_to_phone_in_matching_group_and_profile(self):
        console.save_devices([
            {"id": "P1", "name": "Um", "profile": "populacao", "group": "Centro", "token": "token-p1"},
            {"id": "P2", "name": "Dois", "profile": "populacao", "group": "Centro", "token": "token-p2"},
            {"id": "P3", "name": "Três", "profile": "populacao", "group": "Norte", "token": "token-p3"},
            {"id": "S1", "name": "Resgate", "profile": "servicos", "group": "Centro", "token": "token-s1"},
        ], self.path)
        status, output, sender = self.run_menu(
            ["4", "1", "3", "alto", "Evacuar", "ENVIAR 1", "0"]
        )
        self.assertEqual(status, 0)
        sender.assert_called_once_with("token-p2", {
            "tipo_alerta": "populacao", "nivel_perigo": "alto", "instrucao": "Evacuar"
        })
        self.assertIn("1/1 aceito(s)", output)

    def test_group_send_requires_exact_count_and_does_not_send_on_cancel(self):
        devices = [
            {"id": "P1", "name": "Um", "profile": "populacao", "group": "Centro", "token": "t1"},
            {"id": "P2", "name": "Dois", "profile": "populacao", "group": "Centro", "token": "t2"},
        ]
        console.save_devices(devices, self.path)
        status, output, sender = self.run_menu(["4", "1", "1", "alto", "Evacuar", "ENVIAR 1", "0"])
        self.assertEqual(status, 0)
        self.assertIn("nenhuma mensagem foi enviada", output)
        sender.assert_not_called()
        status, output, sender = self.run_menu(["4", "1", "1", "alto", "Evacuar", "ENVIAR 2", "0"])
        self.assertEqual(status, 0)
        self.assertEqual(sender.call_count, 2)
        self.assertIn("2/2 aceito(s)", output)

    def test_invalid_service_coordinates_prevent_send(self):
        console.save_devices([{"id": "S1", "name": "Resgate", "profile": "servicos",
                              "group": "Brigada", "token": "token-s1"}], self.path)
        status, output, sender = self.run_menu(["5", "1", "1", "alto", "Ir ao local", "91, 0", "0"])
        self.assertEqual(status, 0)
        self.assertIn("Dados inválidos", output)
        sender.assert_not_called()

    def test_corrupt_registry_is_not_overwritten(self):
        self.path.write_text("{broken", encoding="utf-8")
        status, output, sender = self.run_menu([])
        self.assertEqual(status, 1)
        self.assertIn("ilegível", output)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "{broken")
        sender.assert_not_called()


if __name__ == "__main__":
    unittest.main()
