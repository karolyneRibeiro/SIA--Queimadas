"""Consulta confirmações declaradas pelo aplicativo, sem confundi-las com aceitação FCM."""

from __future__ import annotations

from collections.abc import Sequence

from .alert_history import AlertDispatchRecord
from .firebase import init_firebase


def fetch_alert_receipts(records: Sequence[AlertDispatchRecord]) -> dict[str, str]:
    eligible = [item for item in records if item.accepted and item.receipt_id and item.cloud_uid]
    if not eligible:
        return {}
    if not init_firebase():
        raise RuntimeError("Firebase indisponível; confira a conta de serviço.")

    from firebase_admin import firestore

    collection = firestore.client().collection("alert_receipts")
    statuses = {}
    for record in eligible:
        document = collection.document(record.receipt_id).get(timeout=10)
        if not document.exists:
            continue
        data = document.to_dict() or {}
        if data.get("uid") == record.cloud_uid and data.get("status") in {"received", "acknowledged"}:
            statuses[record.receipt_id] = data["status"]
    return statuses
