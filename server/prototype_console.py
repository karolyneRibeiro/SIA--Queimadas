"""Menu local do protótipo para cadastrar aparelhos e enviar alertas FCM."""

from __future__ import annotations

import json
import os
from getpass import getpass
from pathlib import Path
from tempfile import NamedTemporaryFile

from app.alerts import build_alert_data, send_alert_message


REGISTRY_PATH = Path(__file__).with_name("prototype_devices.json")
PROFILES = {"1": "populacao", "2": "servicos"}


def load_devices(path: Path = REGISTRY_PATH) -> list[dict[str, str]]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("Cadastro local ilegível; corrija o arquivo antes de continuar.") from exc
    if not isinstance(data, list) or any(
        not isinstance(item, dict)
        or not all(isinstance(item.get(key), str) and item[key].strip()
                   for key in ("id", "name", "profile", "group", "token"))
        or item["profile"] not in PROFILES.values()
        for item in data
    ):
        raise ValueError("Cadastro local inválido; nenhum dado foi alterado.")
    ids = [item["id"].casefold() for item in data]
    if len(ids) != len(set(ids)):
        raise ValueError("Cadastro local contém identificadores duplicados.")
    return data


def save_devices(devices: list[dict[str, str]], path: Path = REGISTRY_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: str | None = None
    try:
        with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                prefix=".prototype_devices-", suffix=".tmp", delete=False) as file:
            temporary = file.name
            json.dump(devices, file, ensure_ascii=False, indent=2)
            file.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def choose(items: list[str], prompt: str) -> int | None:
    for index, label in enumerate(items, 1):
        print(f"{index} - {label}")
    answer = input(f"{prompt} (0 para cancelar): ").strip()
    if answer == "0":
        return None
    if answer.isdecimal() and 1 <= int(answer) <= len(items):
        return int(answer) - 1
    print("Opção inválida.")
    return None


def register_device(devices: list[dict[str, str]], path: Path) -> None:
    device_id = input("Identificador do celular (ex.: CEL-01): ").strip()
    if not device_id:
        print("Identificador obrigatório; cadastro cancelado.")
        return
    existing = next((item for item in devices if item["id"].casefold() == device_id.casefold()), None)
    if existing:
        print(f"Atualizando {existing['id']} ({existing['name']}).")
    name = input("Nome para identificação: ").strip()
    profile_index = choose(["População", "Serviços de resgate"], "Perfil do aparelho")
    if profile_index is None:
        return
    profile = PROFILES[str(profile_index + 1)]
    group = input("Grupo (ex.: Bairro Centro ou Brigada Norte): ").strip()
    token = getpass("Token FCM do aplicativo (entrada oculta): ").strip()
    if not name or not group or not token:
        print("Nome, grupo e token são obrigatórios; cadastro cancelado.")
        return
    if any(item is not existing and item["token"] == token for item in devices):
        print("Esse token já está associado a outro celular; cadastro cancelado.")
        return
    record = {**(existing or {}), "id": existing["id"] if existing else device_id,
              "name": name, "profile": profile, "group": group, "token": token}
    if existing:
        devices[devices.index(existing)] = record
    else:
        devices.append(record)
    save_devices(devices, path)
    print(f"Celular {record['id']} cadastrado no grupo {group} ({profile}).")


def list_devices(devices: list[dict[str, str]]) -> None:
    if not devices:
        print("Nenhum celular cadastrado.")
        return
    for item in sorted(devices, key=lambda value: (value["profile"], value["group"], value["id"])):
        details = [f"{item['id']} | {item['name']} | {item['profile']} | grupo: {item['group']}"]
        if item.get("model"):
            details.append(f"modelo: {item['model']}")
        if item.get("version_name"):
            details.append(f"versão: {item['version_name']}")
        print(" | ".join(details))


def remove_device(devices: list[dict[str, str]], path: Path) -> None:
    if not devices:
        list_devices(devices)
        return
    index = choose([f"{item['id']} - {item['name']} ({item['group']})" for item in devices],
                   "Remover celular")
    if index is None:
        return
    if input(f"Digite REMOVER para excluir {devices[index]['id']}: ").strip() != "REMOVER":
        print("Exclusão cancelada.")
        return
    removed = devices.pop(index)
    save_devices(devices, path)
    print(f"{removed['id']} removido do cadastro local.")


def select_recipients(devices: list[dict[str, str]], profile: str) -> list[dict[str, str]]:
    candidates = [item for item in devices if item["profile"] == profile]
    if not candidates:
        print("Não há celulares cadastrados para este tipo de alerta.")
        return []
    groups = sorted({item["group"] for item in candidates}, key=str.casefold)
    group_index = choose(groups, "Grupo destinatário")
    if group_index is None:
        return []
    grouped = [item for item in candidates if item["group"] == groups[group_index]]
    target_index = choose(
        ["Todos os celulares deste grupo"] +
        [f"{item['id']} - {item['name']}" for item in grouped], "Celular destinatário")
    if target_index is None:
        return []
    return grouped if target_index == 0 else [grouped[target_index - 1]]


def send_to_selection(devices: list[dict[str, str]], profile: str) -> None:
    recipients = select_recipients(devices, profile)
    if not recipients:
        return
    danger_level = input("Nível de perigo: ")
    instruction = input("Instrução do alerta: ")
    coordinates = input("Coordenadas (latitude, longitude): ") if profile == "servicos" else None
    try:
        payload = build_alert_data(profile, danger_level, instruction, coordinates)
    except ValueError as exc:
        print(f"Dados inválidos: {exc}")
        return
    print("\nPrévia da mensagem:")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    print("Destinatários: " + ", ".join(f"{item['id']} ({item['group']})" for item in recipients))
    count = len(recipients)
    if input(f"Para enviar {count} alerta(s) REAL(IS), digite ENVIAR {count}: ").strip() != f"ENVIAR {count}":
        print("Envio cancelado; nenhuma mensagem foi enviada.")
        return
    accepted = 0
    for item in recipients:
        try:
            message_id = send_alert_message(item["token"], payload)
        except (ValueError, RuntimeError) as exc:
            print(f"{item['id']}: falha no envio: {exc}")
        else:
            accepted += 1
            print(f"{item['id']}: aceito pelo FCM (ID: {message_id}).")
    print(f"Resultado: {accepted}/{count} aceito(s) pelo FCM; entrega no aparelho não confirmada.")


def main(path: Path = REGISTRY_PATH) -> int:
    try:
        devices = load_devices(path)
    except ValueError as exc:
        print(exc)
        return 1
    while True:
        print("\nSIA-Queimadas | Console do protótipo")
        print("1 - Cadastrar ou atualizar celular")
        print("2 - Listar celulares e grupos")
        print("3 - Remover celular")
        print("4 - Enviar alerta à população")
        print("5 - Enviar alerta aos serviços de resgate")
        print("0 - Sair")
        choice = input("Opção: ").strip()
        try:
            if choice == "1":
                register_device(devices, path)
            elif choice == "2":
                list_devices(devices)
            elif choice == "3":
                remove_device(devices, path)
            elif choice in {"4", "5"}:
                send_to_selection(devices, "populacao" if choice == "4" else "servicos")
            elif choice == "0":
                return 0
            else:
                print("Opção inválida.")
        except OSError as exc:
            print(f"Falha no cadastro local: {exc}")
            return 1


if __name__ == "__main__":
    raise SystemExit(main())
