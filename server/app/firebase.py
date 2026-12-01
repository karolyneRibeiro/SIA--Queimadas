from __future__ import annotations

import logging

from firebase_admin import credentials, initialize_app

from .config import settings

logger = logging.getLogger(__name__)
_firebase_app = None


def init_firebase() -> bool:
    global _firebase_app

    if _firebase_app is not None:
        return True

    if not settings.firebase_enabled:
        logger.warning(
            "Arquivo de credenciais do Firebase não encontrado. "
            "A integração com Firebase ficará desativada."
        )
        return False

    try:
        cred = credentials.Certificate(settings.firebase_credentials_path)
        _firebase_app = initialize_app(cred)
        logger.info("Firebase Admin SDK inicializado com sucesso.")
        return True
    except Exception as exc:  # pragma: no cover - depende do ambiente local
        logger.exception("Falha ao inicializar Firebase Admin SDK: %s", exc)
        return False


def firebase_ready() -> bool:
    return _firebase_app is not None
