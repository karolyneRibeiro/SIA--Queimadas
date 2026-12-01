"""Condições meteorológicas pontuais para cidades de referência das regiões."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite
from urllib.parse import urlencode
from urllib.request import Request, urlopen


REGION_LOCATIONS = {
    "Norte": ("Manaus (AM)", -3.1190, -60.0217),
    "Nordeste": ("Recife (PE)", -8.0476, -34.8770),
    "Centro-Oeste": ("Brasília (DF)", -15.7939, -47.8828),
    "Sudeste": ("São Paulo (SP)", -23.5505, -46.6333),
    "Sul": ("Porto Alegre (RS)", -30.0346, -51.2177),
}
CURRENT_FIELDS = ("temperature_2m", "relative_humidity_2m", "wind_speed_10m",
                  "uv_index", "visibility")
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"


@dataclass(frozen=True)
class RegionWeather:
    region: str
    location: str
    observed_at: datetime
    temperature_c: float
    humidity_pct: float
    wind_kmh: float
    uv_index: float
    visibility_km: float


def parse_weather(region: str, payload: dict) -> RegionWeather:
    """Valida as unidades e a leitura atual recebidas da Open-Meteo."""
    if region not in REGION_LOCATIONS:
        raise ValueError("Região inválida.")
    try:
        current = payload["current"]
        units = payload["current_units"]
        expected = {"temperature_2m": "°C", "relative_humidity_2m": "%",
                    "wind_speed_10m": "km/h", "visibility": "m"}
        if any(units.get(field) != unit for field, unit in expected.items()):
            raise ValueError("Unidades meteorológicas inesperadas.")
        values = {field: float(current[field]) for field in CURRENT_FIELDS}
        if not all(isfinite(value) for value in values.values()):
            raise ValueError("Leitura meteorológica inválida.")
        observed_at = datetime.fromisoformat(current["time"])
        if observed_at.tzinfo is None:
            observed_at = observed_at.replace(tzinfo=timezone.utc)
        if not (0 <= values["relative_humidity_2m"] <= 100 and
                values["wind_speed_10m"] >= 0 and values["visibility"] >= 0 and
                values["uv_index"] >= 0):
            raise ValueError("Leitura meteorológica fora dos limites.")
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Resposta meteorológica inválida.") from exc
    return RegionWeather(region, REGION_LOCATIONS[region][0], observed_at,
                         values["temperature_2m"], values["relative_humidity_2m"],
                         values["wind_speed_10m"], values["uv_index"],
                         values["visibility"] / 1000)


def fetch_region_weather(region: str) -> RegionWeather:
    if region not in REGION_LOCATIONS:
        raise ValueError("Região inválida.")
    _, latitude, longitude = REGION_LOCATIONS[region]
    url = FORECAST_URL + "?" + urlencode({
        "latitude": latitude, "longitude": longitude,
        "current": ",".join(CURRENT_FIELDS),
        "timezone": "UTC", "wind_speed_unit": "kmh",
    })
    request = Request(url, headers={"User-Agent": "sia-queimadas/1.0"})
    with urlopen(request, timeout=15) as response:
        payload = json.load(response)
    return parse_weather(region, payload)
