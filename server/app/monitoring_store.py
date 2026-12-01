"""Última consulta de monitoramento em SQLite, separada do histórico de envios."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.fire_data import FireDetection, FirePoint, FireSummary, NasaComparison
from app.fire_events import FireEvent, FireEventsSnapshot
from app.weather_data import RegionWeather


@dataclass(frozen=True)
class MonitoringSnapshot:
    snapshot_id: str
    summary: FireSummary
    comparison: NasaComparison | None
    nasa_error: str | None


@dataclass(frozen=True)
class MonitoringHistoryEntry:
    snapshot_id: str
    updated_at: datetime
    saved_at: datetime
    last_24h: int
    last_7d: int
    by_region: dict[str, int]
    nasa_status: str
    nasa_matches: int | None
    cloud_synced_at: datetime | None


def _connect(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path, timeout=30)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _create_schema(connection: sqlite3.Connection) -> None:
    connection.executescript("""
        CREATE TABLE IF NOT EXISTS monitoring_snapshot (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            snapshot_id TEXT NOT NULL UNIQUE,
            updated_at TEXT NOT NULL,
            saved_at TEXT NOT NULL,
            last_24h INTEGER NOT NULL,
            last_7d INTEGER NOT NULL,
            by_region TEXT NOT NULL,
            nasa_status TEXT NOT NULL DEFAULT 'pending',
            nasa_matches INTEGER,
            nasa_examined INTEGER,
            nasa_error TEXT
        );
        CREATE TABLE IF NOT EXISTS monitoring_detections (
            position INTEGER PRIMARY KEY,
            recorded_at TEXT NOT NULL,
            region TEXT NOT NULL,
            state TEXT NOT NULL,
            satellite TEXT NOT NULL,
            latitude REAL,
            longitude REAL
        );
        CREATE TABLE IF NOT EXISTS monitoring_points (
            source TEXT NOT NULL CHECK (source IN ('inpe', 'nasa')),
            position INTEGER NOT NULL,
            recorded_at TEXT NOT NULL,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            PRIMARY KEY (source, position)
        );
        CREATE TABLE IF NOT EXISTS monitoring_history (
            snapshot_id TEXT PRIMARY KEY,
            updated_at TEXT NOT NULL,
            saved_at TEXT NOT NULL,
            last_24h INTEGER NOT NULL,
            last_7d INTEGER NOT NULL,
            by_region TEXT NOT NULL,
            nasa_status TEXT NOT NULL DEFAULT 'pending',
            nasa_matches INTEGER,
            cloud_synced_at TEXT
        );
        CREATE TABLE IF NOT EXISTS region_weather (
            region TEXT PRIMARY KEY,
            location TEXT NOT NULL,
            observed_at TEXT NOT NULL,
            saved_at TEXT NOT NULL,
            temperature_c REAL NOT NULL,
            humidity_pct REAL NOT NULL,
            wind_kmh REAL NOT NULL,
            uv_index REAL NOT NULL,
            visibility_km REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS fire_events_snapshot (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            updated_at TEXT NOT NULL,
            saved_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS fire_events (
            event_id INTEGER PRIMARY KEY,
            fire_type TEXT NOT NULL,
            status TEXT NOT NULL,
            started_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL,
            area_km2 REAL,
            municipalities TEXT NOT NULL,
            states TEXT NOT NULL,
            last_focus_at TEXT,
            geometry BLOB
        );
    """)
    connection.execute("PRAGMA user_version = 2")


def save_fire_events(path: Path, snapshot: FireEventsSnapshot) -> None:
    """Substitui atomicamente o conjunto de eventos provisórios ativos."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(_connect(path)) as connection:
        _create_schema(connection)
        with connection:
            connection.execute("DELETE FROM fire_events")
            connection.execute("DELETE FROM fire_events_snapshot")
            connection.execute("""INSERT INTO fire_events_snapshot (id, updated_at, saved_at)
                                  VALUES (1, ?, ?)""",
                               (snapshot.updated_at.isoformat(), datetime.now(timezone.utc).isoformat()))
            connection.executemany("""
                INSERT INTO fire_events
                (event_id, fire_type, status, started_at, last_seen_at, area_km2,
                 municipalities, states, last_focus_at, geometry)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, ((item.event_id, item.fire_type, item.status, item.started_at,
                   item.last_seen_at, item.area_km2, item.municipalities, item.states,
                   item.last_focus_at, item.geometry) for item in snapshot.events))


def load_fire_events(path: Path) -> FireEventsSnapshot | None:
    if not path.exists():
        return None
    with closing(_connect(path)) as connection:
        if connection.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' "
                              "AND name = 'fire_events_snapshot'").fetchone() is None:
            return None
        connection.row_factory = sqlite3.Row
        row = connection.execute("SELECT updated_at FROM fire_events_snapshot WHERE id = 1").fetchone()
        if row is None:
            return None
        events = tuple(FireEvent(
            item["event_id"], item["fire_type"], item["status"], item["started_at"],
            item["last_seen_at"], item["area_km2"], item["municipalities"], item["states"],
            item["last_focus_at"], item["geometry"])
            for item in connection.execute("SELECT * FROM fire_events ORDER BY event_id"))
        return FireEventsSnapshot(datetime.fromisoformat(row["updated_at"]), events)


def save_region_weather(path: Path, weather: RegionWeather) -> None:
    """Mantém a última leitura de cada cidade de referência."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(_connect(path)) as connection:
        _create_schema(connection)
        with connection:
            connection.execute("""
                INSERT INTO region_weather
                (region, location, observed_at, saved_at, temperature_c, humidity_pct,
                 wind_kmh, uv_index, visibility_km)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(region) DO UPDATE SET
                    location = excluded.location,
                    observed_at = excluded.observed_at,
                    saved_at = excluded.saved_at,
                    temperature_c = excluded.temperature_c,
                    humidity_pct = excluded.humidity_pct,
                    wind_kmh = excluded.wind_kmh,
                    uv_index = excluded.uv_index,
                    visibility_km = excluded.visibility_km
                WHERE excluded.observed_at >= region_weather.observed_at
            """, (weather.region, weather.location, weather.observed_at.isoformat(),
                  datetime.now(timezone.utc).isoformat(), weather.temperature_c,
                  weather.humidity_pct, weather.wind_kmh, weather.uv_index,
                  weather.visibility_km))


def load_region_weather(path: Path, region: str) -> RegionWeather | None:
    if not path.exists():
        return None
    with closing(_connect(path)) as connection:
        if connection.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' "
                              "AND name = 'region_weather'").fetchone() is None:
            return None
        connection.row_factory = sqlite3.Row
        row = connection.execute("SELECT * FROM region_weather WHERE region = ?", (region,)).fetchone()
        if row is None:
            return None
        return RegionWeather(row["region"], row["location"],
                             datetime.fromisoformat(row["observed_at"]),
                             row["temperature_c"], row["humidity_pct"], row["wind_kmh"],
                             row["uv_index"], row["visibility_km"])


def save_summary(path: Path, summary: FireSummary) -> str:
    """Substitui atomicamente a última leitura e invalida a comparação anterior."""
    if summary.updated_at.tzinfo is None:
        raise ValueError("A atualização precisa ter fuso horário.")
    path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_id = uuid4().hex
    with closing(_connect(path)) as connection:
        _create_schema(connection)
        with connection:
            connection.execute("DELETE FROM monitoring_snapshot")
            connection.execute("DELETE FROM monitoring_detections")
            connection.execute("DELETE FROM monitoring_points")
            connection.execute("""
                INSERT INTO monitoring_snapshot
                (id, snapshot_id, updated_at, saved_at, last_24h, last_7d, by_region)
                VALUES (1, ?, ?, ?, ?, ?, ?)
            """, (snapshot_id, summary.updated_at.isoformat(),
                  datetime.now(timezone.utc).isoformat(), summary.last_24h,
                  summary.last_7d, json.dumps(summary.by_region, ensure_ascii=False)))
            connection.execute("""
                INSERT INTO monitoring_history
                (snapshot_id, updated_at, saved_at, last_24h, last_7d, by_region)
                SELECT snapshot_id, updated_at, saved_at, last_24h, last_7d, by_region
                FROM monitoring_snapshot WHERE id = 1
            """)
            connection.executemany("""
                INSERT INTO monitoring_detections
                (position, recorded_at, region, state, satellite, latitude, longitude)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, ((index, item.recorded_at.isoformat(), item.region, item.state,
                   item.satellite, item.latitude, item.longitude)
                  for index, item in enumerate(summary.detections)))
            connection.executemany("""
                INSERT INTO monitoring_points (source, position, recorded_at, latitude, longitude)
                VALUES ('inpe', ?, ?, ?, ?)
            """, ((index, point.recorded_at.isoformat(), point.latitude, point.longitude)
                  for index, point in enumerate(summary.recent_points)))
    return snapshot_id


def save_comparison(path: Path, snapshot_id: str, comparison: NasaComparison | None,
                    error: str | None = None) -> None:
    """Atualiza apenas a comparação da leitura indicada por snapshot_id."""
    with closing(_connect(path)) as connection:
        with connection:
            result = connection.execute("""
                UPDATE monitoring_snapshot
                SET nasa_status = ?, nasa_matches = ?, nasa_examined = ?, nasa_error = ?
                WHERE id = 1 AND snapshot_id = ?
            """, ("available" if comparison is not None else "unavailable",
                  comparison.matches if comparison is not None else None,
                  comparison.examined if comparison is not None else None,
                  error, snapshot_id))
            if result.rowcount != 1:
                raise ValueError("A consulta de monitoramento já foi substituída.")
            connection.execute("""
                UPDATE monitoring_history SET nasa_status = ?, nasa_matches = ?,
                    cloud_synced_at = NULL WHERE snapshot_id = ?
            """, ("available" if comparison is not None else "unavailable",
                  comparison.matches if comparison is not None else None, snapshot_id))
            connection.execute("DELETE FROM monitoring_points WHERE source = 'nasa'")
            if comparison is not None:
                connection.executemany("""
                    INSERT INTO monitoring_points
                    (source, position, recorded_at, latitude, longitude)
                    VALUES ('nasa', ?, ?, ?, ?)
                """, ((index, point.recorded_at.isoformat(), point.latitude, point.longitude)
                      for index, point in enumerate(comparison.matched_points)))


def list_monitoring_history(path: Path, limit: int = 100,
                            *, unsynced_only: bool = False) -> tuple[MonitoringHistoryEntry, ...]:
    """Lê resumos anteriores sem copiar o catálogo de focos ou dados pessoais."""
    if limit <= 0:
        raise ValueError("Limite inválido para o histórico.")
    if not path.exists():
        return ()
    with closing(_connect(path)) as connection:
        connection.row_factory = sqlite3.Row
        if connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                              "AND name='monitoring_history'").fetchone() is None:
            return ()
        where = "WHERE cloud_synced_at IS NULL AND nasa_status != 'pending'" if unsynced_only else ""
        rows = connection.execute(
            f"SELECT * FROM monitoring_history {where} ORDER BY saved_at DESC LIMIT ?",
            (limit,)).fetchall()
    return tuple(MonitoringHistoryEntry(
        row["snapshot_id"], datetime.fromisoformat(row["updated_at"]),
        datetime.fromisoformat(row["saved_at"]), row["last_24h"], row["last_7d"],
        json.loads(row["by_region"]), row["nasa_status"], row["nasa_matches"],
        datetime.fromisoformat(row["cloud_synced_at"]) if row["cloud_synced_at"] else None,
    ) for row in rows)


def mark_monitoring_synced(path: Path, entry: MonitoringHistoryEntry) -> None:
    with closing(_connect(path)) as connection, connection:
        result = connection.execute("""
            UPDATE monitoring_history SET cloud_synced_at = ?
            WHERE snapshot_id = ? AND nasa_status = ? AND nasa_matches IS ?
              AND nasa_status != 'pending' AND cloud_synced_at IS NULL
        """, (datetime.now(timezone.utc).isoformat(), entry.snapshot_id,
              entry.nasa_status, entry.nasa_matches))
        if result.rowcount != 1:
            raise ValueError("Consulta alterada ou não pronta para sincronização; tente novamente.")


def load_snapshot(path: Path) -> MonitoringSnapshot | None:
    """Lê a última consulta completa sem criar arquivo quando não há cache."""
    if not path.exists():
        return None
    with closing(_connect(path)) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute("SELECT * FROM monitoring_snapshot WHERE id = 1").fetchone()
        if row is None:
            return None
        detections = tuple(FireDetection(
            datetime.fromisoformat(item["recorded_at"]), item["region"], item["state"],
            item["satellite"], item["latitude"], item["longitude"])
            for item in connection.execute("SELECT * FROM monitoring_detections ORDER BY position"))
        points = {source: tuple(FirePoint(
            item["latitude"], item["longitude"], datetime.fromisoformat(item["recorded_at"]))
            for item in connection.execute(
                "SELECT * FROM monitoring_points WHERE source = ? ORDER BY position", (source,)))
            for source in ("inpe", "nasa")}
        summary = FireSummary(row["last_24h"], row["last_7d"],
                              json.loads(row["by_region"]),
                              datetime.fromisoformat(row["updated_at"]),
                              points["inpe"], detections)
        comparison = (NasaComparison(row["nasa_matches"], points["nasa"], row["nasa_examined"])
                      if row["nasa_status"] == "available" else None)
        return MonitoringSnapshot(row["snapshot_id"], summary, comparison, row["nasa_error"])
