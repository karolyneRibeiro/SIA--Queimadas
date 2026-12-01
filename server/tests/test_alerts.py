import unittest

from app.alerts import build_alert_data


class BuildAlertDataTests(unittest.TestCase):
    def test_population_alert_valid(self):
        payload = build_alert_data(
            alert_type='populacao',
            danger_level='alto',
            instruction='Evacuar área',
        )
        self.assertEqual(payload['tipo_alerta'], 'populacao')
        self.assertEqual(payload['nivel_perigo'], 'alto')
        self.assertEqual(payload['instrucao'], 'Evacuar área')

    def test_service_alert_valid(self):
        payload = build_alert_data(
            alert_type='servicos',
            danger_level='medio',
            instruction='Enviar equipe',
            coordinates='-12.5, -38.2',
        )
        self.assertEqual(payload['tipo_alerta'], 'servicos')
        self.assertEqual(payload['coordenadas'], '-12.5, -38.2')

    def test_invalid_coordinates_raise_error(self):
        with self.assertRaises(ValueError):
            build_alert_data(
                alert_type='servicos',
                danger_level='baixo',
                instruction='Validar',
                coordinates='abc',
            )


if __name__ == '__main__':
    unittest.main()
