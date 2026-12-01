from __future__ import annotations

from typing import Literal
from contextlib import asynccontextmanager
import secrets

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from .alerts import build_alert_data, send_alert_message
from .config import settings
from .firebase import firebase_ready, init_firebase

@asynccontextmanager
async def lifespan(application: FastAPI):
    application.state.firebase_ready = init_firebase()
    yield


app = FastAPI(
    lifespan=lifespan,
    title=settings.app_name,
    version="0.1.0",
    description="Backend inicial para o projeto SIA-Queimadas com integrações Firebase.",
)


class AlertRequest(BaseModel):
    alert_type: Literal["populacao", "servicos"]
    danger_level: str = Field(..., min_length=1)
    instruction: str = Field(..., min_length=1)
    coordinates: str | None = None
    registration_token: str = Field(..., min_length=1)


def require_api_key(x_api_key: str = Header(default="")) -> None:
    if not settings.api_key:
        raise HTTPException(status_code=503, detail="Configure ALERT_API_KEY para habilitar o envio pela API.")
    if not secrets.compare_digest(x_api_key.encode(), settings.api_key.encode()):
        raise HTTPException(status_code=401, detail="Chave de API inválida.")


@app.get("/health")
async def health() -> dict[str, object]:
    return {
        "status": "ok",
        "app": settings.app_name,
        "firebase_ready": bool(getattr(app.state, "firebase_ready", firebase_ready())),
        "debug": settings.debug,
    }


@app.get("/api/status")
async def api_status() -> dict[str, object]:
    return {
        "status": "ok",
        "service": settings.app_name,
        "firebase_enabled": settings.firebase_enabled,
        "firebase_ready": bool(getattr(app.state, "firebase_ready", firebase_ready())),
    }


@app.post("/api/alerts", dependencies=[Depends(require_api_key)])
def send_alert(request: AlertRequest) -> dict[str, str]:
    try:
        payload = build_alert_data(
            alert_type=request.alert_type,
            danger_level=request.danger_level,
            instruction=request.instruction,
            coordinates=request.coordinates,
        )
        response = send_alert_message(request.registration_token, payload)
        return {
            "status": "sent",
            "message_id": response,
            "alert_type": request.alert_type,
        }
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/")
async def root() -> dict[str, str]:
    return {"message": "API do projeto SIA-Queimadas está ativa."}
