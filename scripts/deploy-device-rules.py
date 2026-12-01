"""Publica as regras estreitas de cadastro, preservando a política deny-all inicial."""

from __future__ import annotations

import sys
import hashlib
import argparse
from pathlib import Path

import requests
from google.auth.transport.requests import Request
from google.oauth2 import service_account

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
from app.config import settings  # noqa: E402

PROJECT_ID = "monitoramento-de-queimad-58fc5"
API = f"https://firebaserules.googleapis.com/v1/projects/{PROJECT_ID}"
DENY_ALL = """rules_version = '2';

service cloud.firestore {
  match /databases/{database}/documents {
    match /{document=**} {
      allow read, write: if false;
    }
  }
}"""
PREVIOUS_DEVICE_RULES_SHA256 = "c2c3c006ed1c50ff522bfa06efabbb86bf237b742f3ca0846f66d6ed6fc308c6"


def main(*, check_only: bool = False) -> int:
    if not settings.firebase_credentials_path:
        raise RuntimeError("Credencial Firebase não encontrada.")
    credentials = service_account.Credentials.from_service_account_file(
        settings.firebase_credentials_path,
        scopes=["https://www.googleapis.com/auth/cloud-platform"],
    )
    credentials.refresh(Request())
    headers = {"Authorization": f"Bearer {credentials.token}"}
    release_url = f"{API}/releases/cloud.firestore"
    release_response = requests.get(release_url, headers=headers, timeout=15)
    release_response.raise_for_status()
    release = release_response.json()
    current_response = requests.get(
        f"https://firebaserules.googleapis.com/v1/{release['rulesetName']}",
        headers=headers, timeout=15,
    )
    current_response.raise_for_status()
    current = "\n".join(file["content"] for file in current_response.json()["source"]["files"])
    proposed = (ROOT / "firestore.rules").read_text(encoding="utf-8").strip()
    if current.strip() == proposed:
        print("Regras de cadastro já publicadas.")
        return 0
    current_hash = hashlib.sha256(current.strip().encode("utf-8")).hexdigest()
    if current.strip() != DENY_ALL and current_hash != PREVIOUS_DEVICE_RULES_SHA256:
        raise RuntimeError("Regras remotas mudaram; publicação cancelada para preservar outras permissões.")
    if check_only:
        print("Regras remotas reconhecidas; alterações locais prontas para publicação.")
        return 0
    response = requests.post(f"{API}/rulesets", headers=headers,
                             json={"source": {"files": [{"name": "firestore.rules", "content": proposed}]}},
                             timeout=20)
    response.raise_for_status()
    ruleset = response.json()["name"]
    response = requests.patch(release_url, headers=headers,
                              json={"release": {"name": release["name"], "rulesetName": ruleset},
                                    "updateMask": "rulesetName"}, timeout=20)
    response.raise_for_status()
    print("Regras de cadastro publicadas:", response.json()["rulesetName"])
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compara as regras sem publicar")
    raise SystemExit(main(check_only=parser.parse_args().check))
