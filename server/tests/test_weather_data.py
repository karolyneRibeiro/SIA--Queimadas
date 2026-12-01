import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from app.monitoring_store import load_region_weather, save_region_weather
from app.weather_data import REGION_LOCATIONS, RegionWeather, fetch_region_weather, parse_weather


class WeatherDataTests(unittest.TestCase):
    def test_parses_current_weather_and_visibility_units(self):
        payload = {
            "current": {"time": "2026-11-22T12:00", "temperature_2m": 28.5,
                        "relative_humidity_2m": 42, "wind_speed_10m": 12.3,
                        "uv_index": 8.1, "visibility": 9500},
            "current_units": {"temperature_2m": "°C", "relative_humidity_2m": "%",
                              "wind_speed_10m": "km/h", "visibility": "m"},
        }
        weather = parse_weather("Centro-Oeste", payload)
        self.assertEqual(weather.location, "Brasília (DF)")
        self.assertEqual(weather.visibility_km, 9.5)
        self.assertEqual(weather.observed_at, datetime(2026, 11, 22, 12, tzinfo=timezone.utc))
        payload["current_units"]["visibility"] = "km"
        with self.assertRaisesRegex(ValueError, "Resposta meteorológica inválida"):
            parse_weather("Centro-Oeste", payload)

    def test_fetch_uses_reference_coordinates_and_current_fields(self):
        payload = {"current": {"time": "2026-11-22T12:00", "temperature_2m": 30,
                               "relative_humidity_2m": 40, "wind_speed_10m": 10,
                               "uv_index": 5, "visibility": 10000},
                   "current_units": {"temperature_2m": "°C", "relative_humidity_2m": "%",
                                     "wind_speed_10m": "km/h", "visibility": "m"}}
        from io import BytesIO
        import json
        with patch("app.weather_data.urlopen") as open_url:
            open_url.return_value.__enter__.return_value = BytesIO(json.dumps(payload).encode())
            weather = fetch_region_weather("Norte")
        self.assertEqual(weather.location, REGION_LOCATIONS["Norte"][0])
        self.assertIn("current=temperature_2m%2Crelative_humidity_2m%2Cwind_speed_10m%2Cuv_index%2Cvisibility",
                      open_url.call_args.args[0].full_url)

    def test_latest_weather_survives_snapshot_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "monitoring.sqlite3"
            first = RegionWeather("Norte", "Manaus (AM)", datetime.now(timezone.utc),
                                  30, 50, 12, 8, 10)
            save_region_weather(path, first)
            self.assertEqual(load_region_weather(path, "Norte"), first)
            self.assertIsNone(load_region_weather(path, "Sul"))
            latest = RegionWeather("Norte", "Manaus (AM)", datetime.now(timezone.utc),
                                   31, 48, 15, 9, 8)
            save_region_weather(path, latest)
            self.assertEqual(load_region_weather(path, "Norte"), latest)
            older = RegionWeather("Norte", "Manaus (AM)",
                                  latest.observed_at - timedelta(hours=1), 20, 20, 2, 1, 3)
            save_region_weather(path, older)
            self.assertEqual(load_region_weather(path, "Norte"), latest)


if __name__ == "__main__":
    unittest.main()
