"""Histórico local dos envios feitos pelo painel, sem armazenar tokens FCM."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


@dataclass(frozen=True)
class AlertDispatchRecord:
    sent_at: datetime
    recipient_id: str
    recipient_name: str
    alert_type: str
    danger_level: str
    instruction: str
    coordinates: str
    accepted: bool
    receipt_id: str = ""
    cloud_uid: str = ""


def save_dispatch_results(db_path: Path, payload: dict[str, str],
                          recipients: list[dict[str, str]],
                          responses: list[tuple[str, str]],
                          sent_at: datetime | None = None,
                          receipt_ids: dict[str, str] | None = None) -> None:
    """Salva uma linha por destinatário após a tentativa real de envio."""
    if len(recipients) != len(responses) or any(
            recipient["id"] != response_id
            for recipient, (response_id, _) in zip(recipients, responses)):
        raise ValueError("Resultados de envio não correspondem aos destinatários.")
    timestamp = (sent_at or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
    batch_id = uuid4().hex
    with closing(sqlite3.connect(db_path)) as connection, connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS alert_dispatches (
                id INTEGER PRIMARY KEY,
                batch_id TEXT NOT NULL,
                sent_at TEXT NOT NULL,
                recipient_id TEXT NOT NULL,
                recipient_name TEXT NOT NULL,
                alert_type TEXT NOT NULL,
                danger_level TEXT NOT NULL,
                instruction TEXT NOT NULL,
                coordinates TEXT NOT NULL,
                accepted INTEGER NOT NULL,
                receipt_id TEXT NOT NULL DEFAULT '',
                cloud_uid TEXT NOT NULL DEFAULT ''
            )
        """)
        columns = {row[1] for row in connection.execute("PRAGMA table_info(alert_dispatches)")}
        for name in ("receipt_id", "cloud_uid"):
            if name not in columns:
                connection.execute(f"ALTER TABLE alert_dispatches ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")
        connection.executemany("""
            INSERT INTO alert_dispatches (
                batch_id, sent_at, recipient_id, recipient_name, alert_type,
                danger_level, instruction, coordinates, accepted, receipt_id, cloud_uid
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [(batch_id, timestamp, recipient["id"], recipient["name"],
               payload["tipo_alerta"], payload["nivel_perigo"], payload["instrucao"],
               payload.get("coordenadas", ""), int(result.startswith("Aceito pelo FCM:")),
               (receipt_ids or {}).get(recipient["id"], "") if result.startswith("Aceito pelo FCM:") else "",
               recipient.get("cloud_uid", "") if result.startswith("Aceito pelo FCM:") else "")
              for recipient, (_, result) in zip(recipients, responses)])


def list_dispatch_results(db_path: Path, limit: int = 20,
                          offset: int = 0) -> tuple[list[AlertDispatchRecord], int]:
    """Consulta os registros mais recentes sem carregar todo o banco na interface."""
    if not db_path.exists():
        return [], 0
    with closing(sqlite3.connect(db_path)) as connection:
        count = connection.execute("SELECT count(*) FROM alert_dispatches").fetchone()[0]
        columns = {row[1] for row in connection.execute("PRAGMA table_info(alert_dispatches)")}
        receipt_column = "receipt_id" if "receipt_id" in columns else "'' AS receipt_id"
        uid_column = "cloud_uid" if "cloud_uid" in columns else "'' AS cloud_uid"
        rows = connection.execute(f"""
            SELECT sent_at, recipient_id, recipient_name, alert_type, danger_level,
                   instruction, coordinates, accepted, {receipt_column}, {uid_column}
            FROM alert_dispatches ORDER BY id DESC LIMIT ? OFFSET ?
        """, (limit, offset)).fetchall()
    return [AlertDispatchRecord(datetime.fromisoformat(row[0]), *row[1:7], bool(row[7]),
                                row[8], row[9])
            for row in rows], count
