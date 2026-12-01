"""Triagem conservadora de alertas automáticos a partir de sensores distintos."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import isfinite
from pathlib import Path
from uuid import uuid4

from .alerts import build_alert_data, send_alert_message
from .alert_history import save_dispatch_results
from .public_lookup import distance_km
from .recent_fire_data import RecentFireObservation


@dataclass(frozen=True)
class ConfirmedFocus:
    key: str
    latitude: float
    longitude: float
    observed_at: datetime
    inpe_satellite: str
    nasa_satellite: str


@dataclass(frozen=True)
class PlannedAlert:
    focus: ConfirmedFocus
    device: dict[str, str]
    distance_km: float
    danger_level: str


def match_distinct_sensors(inpe: tuple[RecentFireObservation, ...],
                           nasa: tuple[RecentFireObservation, ...],
                           now: datetime) -> tuple[ConfirmedFocus, ...]:
    """GOES-19/ABI e VIIRS nominal/alta: até 3 km, 30 min e 3 h de idade."""
    if now.tzinfo is None:
        raise ValueError("Horário sem fuso")
    now = now.astimezone(timezone.utc)
    recent_goes = [point for point in inpe if point.source == "inpe_10min"
                   and point.satellite.upper() == "GOES-19"
                   and now - timedelta(hours=3) <= point.recorded_at <= now]
    result: dict[str, ConfirmedFocus] = {}
    for viirs in nasa:
        if (viirs.source != "nasa_viirs" or viirs.satellite.upper() not in ("N20", "N21")
                or viirs.confidence.lower() not in ("n", "h")
                or not now - timedelta(hours=3) <= viirs.recorded_at <= now):
            continue
        nearby = [point for point in recent_goes
                  if abs(point.recorded_at - viirs.recorded_at) <= timedelta(minutes=30)
                  and distance_km(point.latitude, point.longitude,
                                  viirs.latitude, viirs.longitude) <= 3]
        if not nearby:
            continue
        nearest = min(nearby, key=lambda point: distance_km(
            point.latitude, point.longitude, viirs.latitude, viirs.longitude))
        key = (f"{viirs.satellite.upper()}:{viirs.recorded_at.isoformat()}:"
               f"{viirs.latitude:.4f}:{viirs.longitude:.4f}")
        result[key] = ConfirmedFocus(key, viirs.latitude, viirs.longitude,
                                     max(viirs.recorded_at, nearest.recorded_at),
                                     nearest.satellite, viirs.satellite)
    return tuple(result.values())


def plan_alerts(foci: tuple[ConfirmedFocus, ...], devices: list[dict[str, str]],
                now: datetime, radius_km: float = 10) -> tuple[PlannedAlert, ...]:
    if now.tzinfo is None or not isfinite(radius_km) or not 0 < radius_km <= 100:
        raise ValueError("Horário ou raio inválido")
    planned = []
    for device in devices:
        if (device.get("profile") != "populacao" or device.get("auto_alert_opt_in") != "true"
                or not device.get("cloud_uid")
                or not device.get("token") or not device.get("id")):
            continue
        try:
            lat, lon = float(device["latitude"]), float(device["longitude"])
            accuracy = float(device["location_accuracy_meters"])
            captured = datetime.fromisoformat(device["location_captured_at"])
        except (KeyError, TypeError, ValueError):
            continue
        if (not all(isfinite(value) for value in (lat, lon, accuracy))
                or not -90 <= lat <= 90 or not -180 <= lon <= 180
                or not 0 <= accuracy <= 1000 or captured.tzinfo is None
                or not now - timedelta(minutes=30) <= captured <= now + timedelta(minutes=5)):
            continue
        possible = [(distance_km(lat, lon, focus.latitude, focus.longitude), focus)
                    for focus in foci]
        possible = [(distance, focus) for distance, focus in possible
                    if distance + accuracy / 1000 <= radius_km]
        if not possible:
            continue
        distance, focus = min(possible, key=lambda pair: pair[0])
        level = ("muito alto" if distance <= 1 else "alto" if distance <= 3 else
                 "médio" if distance <= 6 else "baixo")
        planned.append(PlannedAlert(focus, device, distance, level))
    return tuple(planned)


def _reserve(path: Path, item: PlannedAlert, now: datetime) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=30)) as connection, connection:
        connection.execute("""CREATE TABLE IF NOT EXISTS automatic_alert_attempts (
            focus_key TEXT NOT NULL, device_id TEXT NOT NULL, created_at TEXT NOT NULL,
            latitude REAL NOT NULL, longitude REAL NOT NULL, status TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '', PRIMARY KEY (focus_key, device_id))""")
        connection.execute("BEGIN IMMEDIATE")
        previous = connection.execute("""SELECT latitude, longitude FROM automatic_alert_attempts
            WHERE device_id=? AND created_at>=?""",
            (item.device["id"], (now - timedelta(hours=6)).isoformat())).fetchall()
        if any(distance_km(lat, lon, item.focus.latitude, item.focus.longitude) <= 3
               for lat, lon in previous):
            return False
        try:
            connection.execute("""INSERT INTO automatic_alert_attempts
                (focus_key, device_id, created_at, latitude, longitude, status)
                VALUES (?, ?, ?, ?, ?, 'reserved')""",
                (item.focus.key, item.device["id"], now.isoformat(),
                 item.focus.latitude, item.focus.longitude))
        except sqlite3.IntegrityError:
            return False
    return True


def dispatch_planned_alerts(path: Path, alerts: tuple[PlannedAlert, ...],
                            now: datetime, history_path: Path | None = None) -> tuple[int, int]:
    """Reserva antes do FCM para não reenviar após reinício; falhas exigem análise."""
    accepted = attempted = 0
    for item in alerts:
        if not _reserve(path, item, now):
            continue
        attempted += 1
        payload = build_alert_data(
            "populacao", item.danger_level,
            "Possível foco detectado por satélites nas proximidades. "
            "Verifique canais oficiais e não se aproxime da área.")
        payload["alerta_automatico"] = "1"
        payload["simulacao"] = "0"
        receipt_id = uuid4().hex
        try:
            response = send_alert_message(item.device["token"],
                                          {**payload, "receipt_id": receipt_id})
        except Exception as exc:  # O SDK FCM pode lançar erros de transporte e autenticação.
            status, detail = "failed", str(exc)[:300]
            history_result = f"Falha: {detail}"
        else:
            status, detail = "accepted", "FCM aceitou o envio; entrega não confirmada"
            history_result = f"Aceito pelo FCM: {response}"
            accepted += 1
        with closing(sqlite3.connect(path, timeout=30)) as connection, connection:
            connection.execute("""UPDATE automatic_alert_attempts SET status=?, detail=?
                WHERE focus_key=? AND device_id=?""",
                (status, detail, item.focus.key, item.device["id"]))
        if history_path is not None:
            try:
                save_dispatch_results(history_path, payload, [item.device],
                                      [(item.device["id"], history_result)], now,
                                      {item.device["id"]: receipt_id})
            except (OSError, sqlite3.Error, ValueError):
                # A reserva continua impedindo reenvio mesmo se o histórico falhar.
                pass
    return attempted, accepted
