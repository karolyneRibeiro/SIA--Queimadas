"""Sugestão conservadora de destinatários por área para revisão humana."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from math import isfinite

from .incident_registry import Incident
from .public_lookup import distance_km


@dataclass(frozen=True)
class AreaSelection:
    device_ids: tuple[str, ...]
    missing_location: int
    stale_location: int
    imprecise_location: int
    outside_area: int
    other_profile: int


def select_devices_in_area(devices: list[dict[str, str]], incident: Incident,
                           profile: str, now: datetime) -> AreaSelection:
    """Sugere apenas posições recentes e precisas, sem enviar alertas."""
    if (incident.status != "validated" or incident.radius_km is None or
            not isfinite(incident.radius_km) or not 0 < incident.radius_km <= 100 or
            not all(isfinite(value) for value in (incident.latitude, incident.longitude)) or
            not (-90 <= incident.latitude <= 90 and -180 <= incident.longitude <= 180)):
        raise ValueError("A ocorrência precisa estar validada e ter um raio de aviso.")
    if profile not in ("populacao", "servicos") or now.tzinfo is None:
        raise ValueError("Perfil ou horário inválido para seleção por área.")
    ids: list[str] = []
    missing = stale = imprecise = outside = other = 0
    for item in devices:
        if item.get("profile") != profile:
            other += 1
            continue
        try:
            lat = float(item["latitude"])
            lon = float(item["longitude"])
            accuracy = float(item["location_accuracy_meters"])
            captured = datetime.fromisoformat(item["location_captured_at"])
        except (KeyError, TypeError, ValueError):
            missing += 1
            continue
        if (not all(isfinite(value) for value in (lat, lon, accuracy)) or
                not (-90 <= lat <= 90 and -180 <= lon <= 180) or captured.tzinfo is None):
            missing += 1
            continue
        if captured < now - timedelta(hours=24) or captured > now + timedelta(minutes=5):
            stale += 1
            continue
        if accuracy < 0 or accuracy > 1000:
            imprecise += 1
            continue
        if distance_km(incident.latitude, incident.longitude, lat, lon) + accuracy / 1000 > incident.radius_km:
            outside += 1
            continue
        ids.append(item["id"])
    return AreaSelection(tuple(ids), missing, stale, imprecise, outside, other)
