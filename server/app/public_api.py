"""API somente de leitura para o site público; não inicializa Firebase."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from time import monotonic

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .fire_data import FireSummary, fetch_fire_summary
from .recent_fire_data import RecentFireObservation, fetch_recent_nasa


def _positive_int(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        return default
    return value if value > 0 else default


REFRESH_SECONDS = _positive_int("PUBLIC_REFRESH_SECONDS", 900)
RETRY_SECONDS = _positive_int("PUBLIC_RETRY_SECONDS", 60)
MAX_POINTS = _positive_int("PUBLIC_MAX_POINTS_PER_SOURCE", 300)


def _inpe_points() -> tuple[dict[str, object], ...]:
    summary: FireSummary = fetch_fire_summary()
    cutoff = summary.updated_at - timedelta(hours=24)
    return tuple({
        "latitude": item.latitude,
        "longitude": item.longitude,
        "detectado_em_utc": item.recorded_at.astimezone(timezone.utc).isoformat(),
        "fonte": "inpe",
        "satelite": item.satellite or None,
    } for item in summary.detections
        if item.recorded_at >= cutoff and item.latitude is not None and item.longitude is not None)


def _nasa_points() -> tuple[dict[str, object], ...]:
    observations: tuple[RecentFireObservation, ...] = fetch_recent_nasa()
    return tuple({
        "latitude": item.latitude,
        "longitude": item.longitude,
        "detectado_em_utc": item.recorded_at.astimezone(timezone.utc).isoformat(),
        "fonte": "nasa_viirs",
        "satelite": item.satellite or None,
    } for item in observations)


class SourceCache:
    """Uma atualização por fonte/processo, com resposta antiga enquanto atualiza."""

    def __init__(self, name: str, scope: str, fetch: Callable[[], tuple[dict[str, object], ...]],
                 refresh_seconds: int, retry_seconds: int) -> None:
        self.name = name
        self.scope = scope
        self.fetch = fetch
        self.refresh_seconds = refresh_seconds
        self.retry_seconds = retry_seconds
        self.points: tuple[dict[str, object], ...] | None = None
        self.collected_at: datetime | None = None
        self.failed = False
        self.next_attempt_at = 0.0
        self.task: asyncio.Task[None] | None = None

    async def get(self) -> None:
        now = monotonic()
        if now >= self.next_attempt_at and (self.task is None or self.task.done()):
            # Atribuição sem await: requisições concorrentes compartilham a mesma task.
            self.next_attempt_at = now + self.refresh_seconds
            self.task = asyncio.create_task(self._update())
        if self.points is None and self.task is not None:
            await self.task

    async def _update(self) -> None:
        try:
            points = await asyncio.to_thread(self.fetch)
        except Exception:
            # Não registrar a exceção: urllib pode conter uma URL com credenciais.
            self.failed = True
            self.next_attempt_at = monotonic() + self.retry_seconds
        else:
            self.points = points
            self.collected_at = datetime.now(timezone.utc)
            self.failed = False
            self.next_attempt_at = monotonic() + self.refresh_seconds

    def serialize(self, now: datetime, limit: int) -> tuple[dict[str, object], tuple[dict[str, object], ...]]:
        age = ((now - self.collected_at).total_seconds() if self.collected_at else None)
        status = ("indisponivel" if self.points is None else
                  "desatualizado" if self.failed or age is None or age > self.refresh_seconds else
                  "atual")
        points = self.points or ()
        sampled = (points if len(points) <= limit else
                   tuple(points[index * len(points) // limit] for index in range(limit)))
        return ({
            "estado": status,
            "recorte": self.scope,
            "ultima_coleta_utc": self.collected_at.isoformat() if self.collected_at else None,
            "idade_segundos": round(age) if age is not None else None,
            "total_pontos": len(points),
            "limitado": len(points) > limit,
            "atualizando": self.task is not None and not self.task.done(),
        }, sampled)


class PublicFocosService:
    def __init__(self, inpe_fetch: Callable[[], tuple[dict[str, object], ...]] = _inpe_points,
                 nasa_fetch: Callable[[], tuple[dict[str, object], ...]] = _nasa_points,
                 refresh_seconds: int = REFRESH_SECONDS, retry_seconds: int = RETRY_SECONDS,
                 max_points: int = MAX_POINTS) -> None:
        self.sources = (
            SourceCache("inpe", "Brasil · últimas 24 horas", inpe_fetch, refresh_seconds, retry_seconds),
            SourceCache("nasa_viirs", "América do Sul · últimas 24 horas", nasa_fetch,
                        refresh_seconds, retry_seconds),
        )
        self.max_points = max_points

    async def response(self) -> tuple[int, dict[str, object]]:
        await asyncio.gather(*(source.get() for source in self.sources))
        now = datetime.now(timezone.utc)
        sources: dict[str, dict[str, object]] = {}
        points: list[dict[str, object]] = []
        for source in self.sources:
            metadata, sample = source.serialize(now, self.max_points)
            sources[source.name] = metadata
            points.extend(sample)
        code = 200 if any(source.points is not None for source in self.sources) else 503
        return code, {
            "consultado_em_utc": now.isoformat(),
            "descricao": "Focos de calor detectados por satélite; não confirmam incêndio em campo.",
            "fontes": sources,
            "pontos": points,
            "limitado": any(source.points is not None and len(source.points) > self.max_points
                            for source in self.sources),
        }


app = FastAPI(title="SIA-Queimadas · consulta pública", version="1.0")
local_origins = ("http://127.0.0.1:8080", "http://localhost:8080")
configured_origins = tuple(origin.strip().rstrip("/") for origin in
                           os.getenv("PUBLIC_SITE_ORIGINS", "").split(",") if origin.strip())
app.add_middleware(CORSMiddleware, allow_origins=[*local_origins, *configured_origins],
                   allow_methods=["GET"], allow_headers=["Content-Type"])
app.state.focos_service = PublicFocosService()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/v1/focos")
async def focos() -> JSONResponse:
    code, body = await app.state.focos_service.response()
    return JSONResponse(status_code=code, content=body)
