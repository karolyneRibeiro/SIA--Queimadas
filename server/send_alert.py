from __future__ import annotations

import json
from getpass import getpass

from app.alerts import build_alert_data, send_alert_message


def main() -> int:
    print("Controlador de alertas SIA-Queimadas")
    print("1 - População")
    print("2 - Serviços de resgate")
    choice = input("Tipo de alerta: ").strip()
    alert_types = {"1": "populacao", "2": "servicos"}
    alert_type = alert_types.get(choice)
    if alert_type is None:
        print("Opção inválida.")
        return 1

    danger_level = input("Nível de perigo: ")
    instruction = input("Instrução do alerta: ")
    coordinates = None
    if alert_type == "servicos":
        coordinates = input("Coordenadas (latitude, longitude): ")

    try:
        data = build_alert_data(alert_type, danger_level, instruction, coordinates)
    except ValueError as exc:
        print(f"Dados inválidos: {exc}")
        return 1

    print("\nPrévia da mensagem de dados:")
    print(json.dumps(data, ensure_ascii=False, indent=2))
    registration_token = getpass("Token FCM do dispositivo de teste: ").strip()
    if not registration_token:
        print("Token FCM não pode ficar vazio.")
        return 1

    confirmation = input(
        "Para enviar este alerta real ao dispositivo, digite ENVIAR: "
    )
    if confirmation != "ENVIAR":
        print("Envio cancelado; nenhum alerta foi enviado.")
        return 0

    try:
        message_id = send_alert_message(registration_token, data)
    except (ValueError, RuntimeError) as exc:
        print(f"Não foi possível enviar: {exc}")
        return 1

    print(f"Mensagem aceita pelo FCM. ID: {message_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
