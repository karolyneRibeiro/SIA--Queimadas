"""Contexto meteorologico pontual de uma deteccao, sem prever frente de fogo."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .weather_data import FORECAST_URL


@dataclass(frozen=True)
class FocusWeather:
    observed_at: datetime
    temperature_c: float
    humidity_pct: float
    wind_kmh: float
    wind_direction_degrees: float
    precipitation_mm: float
    spread_conditions: str


def parse_focus_weather(payload: dict) -> FocusWeather:
    """Usa os criterios meteorologicos divulgados pelo Cemaden."""
    try:
        current = payload["current"]
        units = payload["current_units"]
        expected = {"temperature_2m": "°C", "relative_humidity_2m": "%",
                    "wind_speed_10m": "km/h", "wind_direction_10m": "°",
                    "precipitation": "mm"}
        if any(units.get(field) != unit for field, unit in expected.items()):
            raise ValueError("Unidades inesperadas")
        temperature, humidity, wind, direction, rain = (
            float(current[field]) for field in expected)
        observed_at = datetime.fromisoformat(current["time"])
        if observed_at.tzinfo is None:
            observed_at = observed_at.replace(tzinfo=timezone.utc)
        if not all(isfinite(value) for value in (temperature, humidity, wind, direction, rain)):
            raise ValueError("Valor nao finito")
        if not (0 <= humidity <= 100 and wind >= 0 and 0 <= direction <= 360 and rain >= 0):
            raise ValueError("Valor fora da faixa")
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Resposta meteorologica invalida") from exc
    hot_and_dry = temperature > 30 and humidity < 30
    conditions = ("Muito favoráveis" if hot_and_dry and wind > 15 else
                  "Favoráveis" if hot_and_dry else
                  "Critérios simultâneos não atingidos")
    return FocusWeather(observed_at, temperature, humidity, wind, direction, rain, conditions)


def fetch_focus_weather(latitude: float, longitude: float) -> FocusWeather:
    if not (isfinite(latitude) and isfinite(longitude) and
            -90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError("Coordenadas invalidas")
    url = FORECAST_URL + "?" + urlencode({
        "latitude": latitude, "longitude": longitude,
        "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,"
                   "wind_direction_10m,precipitation",
        "timezone": "UTC", "wind_speed_unit": "kmh",
    })
    with urlopen(Request(url, headers={"User-Agent": "sia-queimadas/1.0"}), timeout=15) as response:
        return parse_focus_weather(json.load(response))
