import unittest

from app.focus_weather import parse_focus_weather


def payload(temperature, humidity, wind):
    return {"current": {"time": "2026-11-30T12:00", "temperature_2m": temperature,
                        "relative_humidity_2m": humidity, "wind_speed_10m": wind,
                        "wind_direction_10m": 90, "precipitation": 0},
            "current_units": {"temperature_2m": "°C", "relative_humidity_2m": "%",
                              "wind_speed_10m": "km/h", "wind_direction_10m": "°",
                              "precipitation": "mm"}}


class FocusWeatherTests(unittest.TestCase):
    def test_cemaden_conditions_require_simultaneous_thresholds(self):
        self.assertEqual(parse_focus_weather(payload(31, 29, 16)).spread_conditions,
                         "Muito favoráveis")
        self.assertEqual(parse_focus_weather(payload(31, 29, 15)).spread_conditions,
                         "Favoráveis")
        self.assertEqual(parse_focus_weather(payload(30, 29, 20)).spread_conditions,
                         "Critérios simultâneos não atingidos")

    def test_rejects_wrong_units_and_invalid_measurements(self):
        bad = payload(31, 29, 16)
        bad["current_units"]["wind_speed_10m"] = "m/s"
        with self.assertRaises(ValueError):
            parse_focus_weather(bad)
        with self.assertRaises(ValueError):
            parse_focus_weather(payload(31, 110, 16))
