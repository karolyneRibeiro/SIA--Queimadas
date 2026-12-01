from __future__ import annotations

import math
from datetime import timedelta
from typing import Any

from firebase_admin import messaging
from firebase_admin.exceptions import FirebaseError

from .firebase import init_firebase


def build_alert_data(
    alert_type: str,
    danger_level: str,
    instruction: str,
    coordinates: str | None = None,
) -> dict[str, str]:
    if alert_type not in {"populacao", "servicos"}:
        raise ValueError("tipo_alerta deve ser 'populacao' ou 'servicos'.")

    danger_level = danger_level.strip()
    instruction = instruction.strip()
    if not danger_level:
        raise ValueError("nivel_perigo não pode ficar vazio.")
    if not instruction:
        raise ValueError("instrucao não pode ficar vazia.")

    data: dict[str, str] = {
        "tipo_alerta": alert_type,
        "nivel_perigo": danger_level,
        "instrucao": instruction,
    }

    if alert_type == "servicos":
        if coordinates is None:
            raise ValueError("coordenadas são obrigatórias para alertas de serviços.")

        raw = [part.strip() for part in coordinates.split(",")]
        if len(raw) != 2:
            raise ValueError("Use coordenadas no formato latitude, longitude.")

        try:
            latitude, longitude = (float(part) for part in raw)
        except ValueError as exc:
            raise ValueError("Latitude e longitude precisam ser números.") from exc

        if not math.isfinite(latitude) or not -90 <= latitude <= 90:
            raise ValueError("Latitude deve estar entre -90 e 90.")
        if not math.isfinite(longitude) or not -180 <= longitude <= 180:
            raise ValueError("Longitude deve estar entre -180 e 180.")

        data["coordenadas"] = f"{latitude}, {longitude}"

    return data


def send_alert_message(registration_token: str, payload: dict[str, Any]) -> str:
    registration_token = registration_token.strip()
    if not registration_token:
        raise ValueError("registration_token não pode estar vazio.")

    if not init_firebase():
        raise RuntimeError("Firebase não inicializado. Verifique a credencial local.")

    message = messaging.Message(
        data={k: str(v) for k, v in payload.items()},
        token=registration_token,
        android=messaging.AndroidConfig(priority="high", ttl=timedelta(seconds=60)),
    )

    try:
        return messaging.send(message)
    except FirebaseError as exc:
        raise RuntimeError(f"O Firebase rejeitou o envio: {exc}") from exc


def send_alert_payload(registration_token: str, alert_type: str, danger_level: str, instruction: str, coordinates: str | None = None) -> str:
    payload = build_alert_data(alert_type, danger_level, instruction, coordinates)
    return send_alert_message(registration_token, payload)
