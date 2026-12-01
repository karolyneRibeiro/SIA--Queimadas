"""Descoberta de instalações que se registraram no Cloud Firestore."""

from __future__ import annotations

from datetime import datetime, timezone
import math

from firebase_admin import firestore

from .firebase import init_firebase


COLLECTION = "prototype_devices"
MODEL_NAMES = {
    "CPH2695": "OPPO A5 Pro 5G",
    "SM-S711B": "Samsung Galaxy S23 FE",
    "SM-G965F": "Samsung Galaxy S9+",
}


def commercial_model(item: dict[str, str]) -> str:
    model = item.get("model", "").strip()
    if model in MODEL_NAMES:
        return MODEL_NAMES[model]
    manufacturer = item.get("manufacturer", "").strip()
    if not manufacturer and model.startswith("SM-"):
        manufacturer = "Samsung"
    if not manufacturer and model.startswith("CPH"):
        manufacturer = "OPPO"
    if not model:
        return manufacturer or "Modelo não informado"
    return model if not manufacturer or model.casefold().startswith(manufacturer.casefold()) else f"{manufacturer} {model}"


def readable_location(value: object) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    latitude, longitude = value.get("latitude"), value.get("longitude")
    accuracy, captured_at = value.get("accuracyMeters"), value.get("capturedAtMs")
    if any(not isinstance(number, (int, float)) or isinstance(number, bool) or
           not math.isfinite(number) for number in (latitude, longitude, accuracy, captured_at)):
        return {}
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180 and
            0 <= accuracy <= 1000000 and captured_at > 0):
        return {}
    try:
        timestamp = datetime.fromtimestamp(captured_at / 1000, tz=timezone.utc).isoformat()
    except (OverflowError, OSError, ValueError):
        return {}
    return {"latitude": str(latitude), "longitude": str(longitude),
            "location_accuracy_meters": str(accuracy), "location_captured_at": timestamp}


def fetch_cloud_devices() -> list[dict[str, str]]:
    if not init_firebase():
        raise RuntimeError("Firebase não inicializado; confira a conta de serviço.")
    records = []
    for document in firestore.client().collection(COLLECTION).stream(timeout=10):
        data = document.to_dict() or {}
        token = data.get("fcmToken")
        if not isinstance(token, str) or not token.strip():
            continue
        last_seen = data.get("lastSeen")
        records.append({
            "uid": document.id,
            "token": token.strip(),
            "model": str(data.get("model") or "Android")[:80],
            "manufacturer": str(data.get("manufacturer") or "")[:80],
            "version_name": str(data.get("versionName") or ""),
            "version_code": str(data.get("versionCode") or ""),
            "last_seen": last_seen.isoformat() if hasattr(last_seen, "isoformat") else "",
            "auto_alert_opt_in": "true" if data.get("autoAlertsOptIn") is True else "false",
            **readable_location(data.get("lastLocation")),
        })
    return records


def merge_cloud_devices(
    local: list[dict[str, str]], cloud: list[dict[str, str]],
) -> tuple[list[dict[str, str]], int]:
    """Preserva nome/grupo locais e atualiza o token ao renovar no aparelho."""
    merged = [item.copy() for item in local]
    added = 0
    for remote in cloud:
        uid, token = remote.get("uid", "").strip(), remote.get("token", "").strip()
        if not uid or not token:
            continue
        existing = next((item for item in merged if item.get("cloud_uid") == uid), None)
        if existing is None:
            existing = next((item for item in merged if item["token"] == token), None)
        if existing is None:
            short_id = f"AUTO-{uid[:10]}"
            if any(item["id"].casefold() == short_id.casefold() for item in merged):
                continue
            existing = {"id": short_id, "name": remote.get("model") or "Android",
                        "profile": "populacao", "group": "Sem grupo", "token": token}
            merged.append(existing)
            added += 1
        existing["cloud_uid"] = uid
        existing["token"] = token
        existing["model"] = remote.get("model") or "Android"
        existing["manufacturer"] = remote.get("manufacturer", "")
        existing["version_name"] = remote.get("version_name", "")
        existing["version_code"] = remote.get("version_code", "")
        existing["last_seen"] = remote.get("last_seen", "")
        existing["auto_alert_opt_in"] = remote.get("auto_alert_opt_in", "false")
        for key in ("latitude", "longitude", "location_accuracy_meters", "location_captured_at"):
            if key in remote:
                existing[key] = remote[key]
    return merged, added
