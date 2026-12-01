"""Envio opcional de resumos agregados do monitoramento ao Firestore."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from .monitoring_store import (MonitoringHistoryEntry, list_monitoring_history,
                               mark_monitoring_synced)


COLLECTION = "monitoring_history"


def upload_to_firestore(entry: MonitoringHistoryEntry) -> None:
    """Envia somente contagens agregadas; o ID torna a operação repetível."""
    from firebase_admin import firestore

    from .firebase import init_firebase

    if not init_firebase():
        raise RuntimeError("Firebase indisponível; confira a conta de serviço.")
    firestore.client().collection(COLLECTION).document(entry.snapshot_id).set({
        "sourceUpdatedAt": entry.updated_at.isoformat(),
        "savedAt": entry.saved_at.isoformat(),
        "last24h": entry.last_24h,
        "last7d": entry.last_7d,
        "byRegion": entry.by_region,
        "nasaStatus": entry.nasa_status,
        "nasaMatches": entry.nasa_matches,
    })


def sync_monitoring_history(path: Path,
                            upload: Callable[[MonitoringHistoryEntry], None] = upload_to_firestore,
                            limit: int = 50) -> int:
    """Marca cada resumo após envio; falhas ficam pendentes para nova tentativa."""
    entries = list_monitoring_history(path, limit, unsynced_only=True)
    count = 0
    for entry in reversed(entries):
        upload(entry)
        mark_monitoring_synced(path, entry)
        count += 1
    return count
