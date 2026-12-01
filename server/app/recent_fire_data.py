"""Leituras recentes dos catalogos, separadas dos totais brasileiros do INPE."""

from __future__ import annotations

import csv
import io
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import isfinite
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

from .fire_data import NASA_VIIRS_21_URL, NASA_VIIRS_URL


INPE_RECENT_URL = ("https://dataserver-coids.inpe.br/queimadas/queimadas/focos/"
                   "csv/10min/focos_10min_{date}_{time}.csv")


@dataclass(frozen=True)
class RecentFireObservation:
    source: str
    satellite: str
    recorded_at: datetime
    latitude: float
    longitude: float
    confidence: str = ""


def _valid_point(latitude: float, longitude: float, recorded: datetime, now: datetime) -> bool:
    return (isfinite(latitude) and isfinite(longitude) and
            -90 <= latitude <= 90 and -180 <= longitude <= 180 and
            now - timedelta(hours=24) <= recorded <= now)


def parse_inpe_recent_csv(contents: str, now: datetime) -> tuple[RecentFireObservation, ...]:
    """CSV de dez minutos nao informa pais, estado ou ID da deteccao."""
    reader = csv.DictReader(io.StringIO(contents.lstrip("\ufeff")))
    if not reader.fieldnames or not {"lat", "lon", "satelite", "data"} <= set(reader.fieldnames):
        raise ValueError("CSV recente do INPE sem colunas esperadas")
    points = []
    for row in reader:
        try:
            latitude, longitude = float(row["lat"]), float(row["lon"])
            recorded = datetime.strptime(row["data"].strip(), "%Y-%m-%d %H:%M:%S").replace(
                tzinfo=timezone.utc)
            satellite = row["satelite"].strip()
        except (TypeError, ValueError, KeyError):
            continue
        if satellite and _valid_point(latitude, longitude, recorded, now):
            points.append(RecentFireObservation("inpe_10min", satellite,
                                                recorded, latitude, longitude))
    return tuple(points)


def parse_nasa_viirs_csv(contents: str, now: datetime) -> tuple[RecentFireObservation, ...]:
    reader = csv.DictReader(io.StringIO(contents.lstrip("\ufeff")))
    required = {"latitude", "longitude", "acq_date", "acq_time", "satellite", "confidence"}
    if not reader.fieldnames or not required <= set(reader.fieldnames):
        raise ValueError("CSV VIIRS da NASA sem colunas esperadas")
    points = []
    for row in reader:
        try:
            latitude, longitude = float(row["latitude"]), float(row["longitude"])
            recorded = datetime.strptime(row["acq_date"] + row["acq_time"].zfill(4),
                                         "%Y-%m-%d%H%M").replace(tzinfo=timezone.utc)
            satellite = row["satellite"].strip()
            confidence = row["confidence"].strip()
        except (TypeError, ValueError, KeyError):
            continue
        if satellite and _valid_point(latitude, longitude, recorded, now):
            points.append(RecentFireObservation("nasa_viirs", satellite,
                                                recorded, latitude, longitude, confidence))
    return tuple(points)


def fetch_recent_inpe(now: datetime | None = None) -> tuple[RecentFireObservation, ...]:
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    slot = now.replace(minute=now.minute // 10 * 10, second=0, microsecond=0)
    observations: dict[tuple, RecentFireObservation] = {}
    succeeded = 0
    for offset in range(18):
        current = slot - timedelta(minutes=offset * 10)
        url = INPE_RECENT_URL.format(date=current.strftime("%Y%m%d"),
                                     time=current.strftime("%H%M"))
        try:
            with urlopen(url, timeout=10) as response:
                contents = response.read().decode("utf-8-sig")
        except HTTPError as exc:
            exc.close()
            if exc.code == 404:
                continue
            raise
        points = parse_inpe_recent_csv(contents, now)
        succeeded += 1
        for point in points:
            observations[(point.satellite, point.recorded_at,
                          point.latitude, point.longitude)] = point
    if not succeeded:
        raise OSError("INPE 10 min indisponível nas últimas três horas")
    return tuple(observations.values())


def fetch_recent_nasa(now: datetime | None = None) -> tuple[RecentFireObservation, ...]:
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    observations: dict[tuple, RecentFireObservation] = {}
    errors = []
    for url in (NASA_VIIRS_URL, NASA_VIIRS_21_URL):
        try:
            with urlopen(url, timeout=15) as response:
                points = parse_nasa_viirs_csv(response.read().decode("utf-8-sig"), now)
        except (OSError, UnicodeError, ValueError) as exc:
            errors.append(exc)
            continue
        for point in points:
            observations[(point.satellite, point.recorded_at,
                          point.latitude, point.longitude)] = point
    if errors:
        raise OSError(f"NASA VIIRS incompleta: {errors[0]}")
    return tuple(observations.values())


def save_recent_observations(path: Path, source: str,
                             observations: tuple[RecentFireObservation, ...],
                             fetched_at: datetime) -> None:
    if source not in ("inpe_10min", "nasa_viirs") or fetched_at.tzinfo is None:
        raise ValueError("Fonte ou horario invalidos")
    if any(point.source != source for point in observations):
        raise ValueError("Leituras de fontes diferentes")
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=30)) as connection, connection:
        connection.execute("""CREATE TABLE IF NOT EXISTS recent_fire_observations (
            source TEXT NOT NULL, satellite TEXT NOT NULL, recorded_at TEXT NOT NULL,
            latitude REAL NOT NULL, longitude REAL NOT NULL, confidence TEXT NOT NULL,
            fetched_at TEXT NOT NULL,
            PRIMARY KEY (source, satellite, recorded_at, latitude, longitude)
        )""")
        connection.execute("DELETE FROM recent_fire_observations WHERE source = ?", (source,))
        connection.executemany("""INSERT INTO recent_fire_observations
            (source, satellite, recorded_at, latitude, longitude, confidence, fetched_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)""", (
                (point.source, point.satellite, point.recorded_at.isoformat(),
                 point.latitude, point.longitude, point.confidence, fetched_at.isoformat())
                for point in observations))
