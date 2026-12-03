"""Busca de locais e detecções próximas para a versão pública do painel."""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from math import atan2, cos, radians, sin, sqrt
from urllib.parse import urlencode
from urllib.request import urlopen

from app.fire_data import STATE_NAMES, FireDetection


GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
CEP_URL = "https://viacep.com.br/ws/{cep}/json/"


def _normalized_name(name: str) -> str:
    return "".join(char for char in unicodedata.normalize("NFKD", name.upper())
                   if not unicodedata.combining(char))


def _state_code(name: str) -> str:
    normalized = _normalized_name(name)
    return STATE_NAMES.get(normalized, normalized)


@dataclass(frozen=True)
class SearchPlace:
    name: str
    latitude: float
    longitude: float


@dataclass(frozen=True)
class NearbyDetection:
    detection: FireDetection
    distance_km: float


def search_brazilian_places(query: str) -> tuple[SearchPlace, ...]:
    """Encontra cidades ou CEPs brasileiros, sem guardar a busca do visitante."""
    query = query.strip()
    if len(query) < 2:
        raise ValueError("Digite uma cidade ou CEP com pelo menos 2 caracteres.")
    if re.fullmatch(r"[0-9-]+", query):
        if not re.fullmatch(r"[0-9]{5}-?[0-9]{3}", query):
            raise ValueError("Digite um CEP com 8 dígitos.")
        cep = query.replace("-", "")
        with urlopen(CEP_URL.format(cep=cep), timeout=10) as response:
            address = json.load(response)
        if not isinstance(address, dict):
            raise ValueError("Resposta de CEP inválida.")
        if address.get("erro"):
            return ()
        city, state = address.get("localidade"), address.get("uf")
        if not isinstance(city, str) or not isinstance(state, str) or not city or not state:
            raise ValueError("CEP sem cidade ou estado.")
        places = search_brazilian_places(f"{city}, {state}")
        city_place = next((place for place in places
                           if _normalized_name(place.name.split(",", 1)[0]) == _normalized_name(city)
                           and _state_code(place.name.rsplit(", ", 1)[-1]) == state.upper()), None)
        if city_place is None:
            return ()
        return (SearchPlace(f"{city}, {state} · centro da cidade (CEP {query})",
                            city_place.latitude, city_place.longitude),)
    url = GEOCODING_URL + "?" + urlencode({
        "name": query, "count": 5, "language": "pt", "countryCode": "BR",
    })
    with urlopen(url, timeout=10) as response:
        data = json.load(response)
    if not isinstance(data, dict):
        raise ValueError("Resposta de busca de locais inválida.")
    places = []
    for item in data.get("results", []):
        if item.get("country_code") != "BR":
            continue
        latitude, longitude = item.get("latitude"), item.get("longitude")
        if not isinstance(latitude, (int, float)) or not isinstance(longitude, (int, float)):
            continue
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            continue
        name = ", ".join(part for part in (item.get("name"), item.get("admin1")) if part)
        places.append(SearchPlace(name, float(latitude), float(longitude)))
    return tuple(places)


def distance_km(first_lat: float, first_lon: float, second_lat: float, second_lon: float) -> float:
    """Distância aproximada em linha reta entre duas coordenadas WGS84."""
    lat1, lat2 = radians(first_lat), radians(second_lat)
    delta_lat, delta_lon = lat2 - lat1, radians(second_lon - first_lon)
    a = sin(delta_lat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(delta_lon / 2) ** 2
    a = min(1.0, max(0.0, a))
    return 6371.0 * 2 * atan2(sqrt(a), sqrt(1 - a))


def nearby_detections(
    detections: tuple[FireDetection, ...], place: SearchPlace,
    radius_km: int, hours: int, reference_time: datetime,
) -> tuple[NearbyDetection, ...]:
    """Filtra o catálogo completo, sem usar a amostra visual do mapa."""
    if radius_km <= 0 or hours <= 0 or reference_time.tzinfo is None:
        raise ValueError("Raio, período e horário de consulta precisam ser válidos.")
    cutoff = reference_time - timedelta(hours=hours)
    found = []
    for item in detections:
        if item.latitude is None or item.longitude is None:
            continue
        if not cutoff <= item.recorded_at <= reference_time:
            continue
        distance = distance_km(place.latitude, place.longitude, item.latitude, item.longitude)
        if distance <= radius_km:
            found.append(NearbyDetection(item, distance))
    return tuple(sorted(found, key=lambda entry: entry.distance_km))
