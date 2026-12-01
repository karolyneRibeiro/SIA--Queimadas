"""Registro local de eventos submetidos à análise de um operador."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path
from uuid import uuid4

from .fire_events import FireEvent, event_bounds


@dataclass(frozen=True)
class Incident:
    incident_id: str
    source_event_id: int
    source_updated_at: datetime
    fire_type: str
    states: str
    municipalities: str
    latitude: float
    longitude: float
    estimated_area_km2: float | None
    status: str
    created_at: datetime
    reviewed_at: datetime | None
    reviewer: str
    review_note: str
    radius_km: float | None


def _schema(connection: sqlite3.Connection) -> None:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS reviewed_incidents (
            incident_id TEXT PRIMARY KEY,
            source_event_id INTEGER NOT NULL UNIQUE,
            source_updated_at TEXT NOT NULL,
            fire_type TEXT NOT NULL,
            states TEXT NOT NULL,
            municipalities TEXT NOT NULL,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            estimated_area_km2 REAL,
            status TEXT NOT NULL CHECK (status IN ('pending', 'validated', 'rejected')),
            created_at TEXT NOT NULL,
            reviewed_at TEXT,
            reviewer TEXT NOT NULL DEFAULT '',
            review_note TEXT NOT NULL DEFAULT '',
            radius_km REAL
        )
    """)


def _row_incident(row: sqlite3.Row) -> Incident:
    return Incident(
        row["incident_id"], row["source_event_id"],
        datetime.fromisoformat(row["source_updated_at"]), row["fire_type"],
        row["states"], row["municipalities"], row["latitude"], row["longitude"],
        row["estimated_area_km2"], row["status"], datetime.fromisoformat(row["created_at"]),
        datetime.fromisoformat(row["reviewed_at"]) if row["reviewed_at"] else None,
        row["reviewer"], row["review_note"], row["radius_km"],
    )


def register_event(path: Path, event: FireEvent, source_updated_at: datetime) -> Incident:
    """Copia um evento provisório para análise; não o valida nem envia alertas."""
    if source_updated_at.tzinfo is None:
        raise ValueError("A atualização do evento precisa ter fuso horário.")
    center = event_bounds(event.geometry)
    if center is None:
        raise ValueError("Evento sem coordenadas válidas para análise.")
    path.parent.mkdir(parents=True, exist_ok=True)
    incident_id = uuid4().hex
    created_at = datetime.now(timezone.utc)
    with closing(sqlite3.connect(path)) as connection:
        connection.row_factory = sqlite3.Row
        with connection:
            _schema(connection)
            try:
                connection.execute("""
                    INSERT INTO reviewed_incidents
                    (incident_id, source_event_id, source_updated_at, fire_type, states,
                     municipalities, latitude, longitude, estimated_area_km2, status, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                """, (incident_id, event.event_id, source_updated_at.astimezone(timezone.utc).isoformat(),
                      event.fire_type, event.states, event.municipalities, *center,
                      event.area_km2, created_at.isoformat()))
            except sqlite3.IntegrityError as exc:
                raise ValueError("Este evento já foi cadastrado para análise.") from exc
            row = connection.execute("SELECT * FROM reviewed_incidents WHERE incident_id = ?",
                                     (incident_id,)).fetchone()
    return _row_incident(row)


def list_incidents(path: Path, limit: int = 100) -> tuple[Incident, ...]:
    if not path.exists():
        return ()
    with closing(sqlite3.connect(path)) as connection:
        connection.row_factory = sqlite3.Row
        if connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                              "AND name='reviewed_incidents'").fetchone() is None:
            return ()
        rows = connection.execute("SELECT * FROM reviewed_incidents ORDER BY created_at DESC "
                                  "LIMIT ?", (limit,)).fetchall()
    return tuple(_row_incident(row) for row in rows)


def review_incident(path: Path, incident_id: str, decision: str,
                    reviewer: str, note: str, radius_km: float | None = None) -> Incident:
    """Registra uma decisão humana única; validado significa triado, não vistoriado."""
    reviewer, note = reviewer.strip(), note.strip()
    if decision not in ("validated", "rejected"):
        raise ValueError("Decisão inválida.")
    if not reviewer or not note:
        raise ValueError("Informe responsável e justificativa da análise.")
    if decision == "validated":
        if radius_km is None or not isfinite(radius_km) or not 0 < radius_km <= 100:
            raise ValueError("Informe um raio de aviso entre 0 e 100 km.")
    else:
        radius_km = None
    with closing(sqlite3.connect(path)) as connection:
        connection.row_factory = sqlite3.Row
        with connection:
            changed = connection.execute("""
                UPDATE reviewed_incidents
                SET status=?, reviewed_at=?, reviewer=?, review_note=?, radius_km=?
                WHERE incident_id=? AND status='pending'
            """, (decision, datetime.now(timezone.utc).isoformat(), reviewer, note,
                  radius_km, incident_id))
            if changed.rowcount != 1:
                raise ValueError("Ocorrência inexistente ou já analisada.")
            row = connection.execute("SELECT * FROM reviewed_incidents WHERE incident_id=?",
                                     (incident_id,)).fetchone()
    return _row_incident(row)
