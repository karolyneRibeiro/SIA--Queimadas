"""API somente de leitura para o site público; não inicializa Firebase."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from time import monotonic

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .fire_data import REGIONS, FireDetection, FireSummary, fetch_fire_summary
from .public_lookup import SearchPlace, nearby_detections, search_brazilian_places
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


@dataclass(frozen=True)
class SourceData:
    points: tuple[dict[str, object], ...]
    latest_observation_at: datetime | None = None
    detections: tuple[FireDetection, ...] = ()
    reference_at: datetime | None = None
    last_24h: int | None = None
    last_7d: int | None = None
    by_region_24h: dict[str, int] | None = None
    by_region_7d: dict[str, int] | None = None


def _inpe_points() -> SourceData:
    summary: FireSummary = fetch_fire_summary()
    cutoff = summary.updated_at - timedelta(hours=24)
    points = tuple({
        "latitude": item.latitude,
        "longitude": item.longitude,
        "detectado_em_utc": item.recorded_at.astimezone(timezone.utc).isoformat(),
        "fonte": "inpe",
        "satelite": item.satellite or None,
    } for item in summary.detections
        if item.recorded_at >= cutoff and item.latitude is not None and item.longitude is not None)
    by_region_24h = {region: 0 for region in REGIONS}
    for item in summary.detections:
        if item.recorded_at >= cutoff:
            by_region_24h[item.region] += 1
    return SourceData(
        points, max((item.recorded_at for item in summary.detections
                     if item.recorded_at >= cutoff), default=None),
        tuple(item for item in summary.detections
              if item.latitude is not None and item.longitude is not None),
        summary.updated_at, summary.last_24h, summary.last_7d,
        by_region_24h, summary.by_region,
    )


def _nasa_points() -> SourceData:
    observations: tuple[RecentFireObservation, ...] = fetch_recent_nasa()
    points = tuple({
        "latitude": item.latitude,
        "longitude": item.longitude,
        "detectado_em_utc": item.recorded_at.astimezone(timezone.utc).isoformat(),
        "fonte": "nasa_viirs",
        "satelite": item.satellite or None,
    } for item in observations)
    return SourceData(points, max((item.recorded_at for item in observations), default=None))


def _places(query: str) -> tuple[SearchPlace, ...]:
    return search_brazilian_places(query)


class SourceCache:
    """Uma atualização por fonte/processo, com resposta antiga enquanto atualiza."""

    def __init__(self, name: str, scope: str,
                 fetch: Callable[[], SourceData | tuple[dict[str, object], ...]],
                 refresh_seconds: int, retry_seconds: int) -> None:
        self.name = name
        self.scope = scope
        self.fetch = fetch
        self.refresh_seconds = refresh_seconds
        self.retry_seconds = retry_seconds
        self.points: tuple[dict[str, object], ...] | None = None
        self.data: SourceData | None = None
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
            result = await asyncio.to_thread(self.fetch)
        except Exception:
            # Não registrar a exceção: urllib pode conter uma URL com credenciais.
            self.failed = True
            self.next_attempt_at = monotonic() + self.retry_seconds
        else:
            self.data = result if isinstance(result, SourceData) else SourceData(result)
            self.points = self.data.points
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
            "ultima_deteccao_utc": (self.data.latest_observation_at.isoformat()
                                     if self.data and self.data.latest_observation_at else None),
            "idade_segundos": round(age) if age is not None else None,
            "total_pontos": len(points),
            "limitado": len(points) > limit,
            "atualizando": self.task is not None and not self.task.done(),
        }, sampled)


class PublicFocosService:
    def __init__(self, inpe_fetch: Callable[[], SourceData | tuple[dict[str, object], ...]] = _inpe_points,
                 nasa_fetch: Callable[[], SourceData | tuple[dict[str, object], ...]] = _nasa_points,
                 refresh_seconds: int = REFRESH_SECONDS, retry_seconds: int = RETRY_SECONDS,
                 max_points: int = MAX_POINTS) -> None:
        self.sources = (
            SourceCache("inpe", "Brasil · últimas 24 horas", inpe_fetch, refresh_seconds, retry_seconds),
            SourceCache("nasa_viirs", "América do Sul · últimas 24 horas", nasa_fetch,
                        refresh_seconds, retry_seconds),
        )
        self.max_points = max_points
        self.lookup_semaphore = asyncio.Semaphore(4)
        self.places_semaphore = asyncio.Semaphore(4)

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
        inpe_data = self.sources[0].data
        summary = ({
            "ultimas_24h": inpe_data.last_24h,
            "ultimos_7d": inpe_data.last_7d,
            "por_regiao_24h": inpe_data.by_region_24h,
            "por_regiao_7d": inpe_data.by_region_7d,
        } if inpe_data and inpe_data.last_7d is not None else None)
        return code, {
            "consultado_em_utc": now.isoformat(),
            "descricao": "Focos de calor detectados por satélite; não confirmam incêndio em campo.",
            "fontes": sources,
            "resumo_inpe": summary,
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


@app.get("/api/v1/locais")
async def locais(q: str = Query(min_length=2, max_length=80)) -> dict[str, object]:
    try:
        async with app.state.focos_service.places_semaphore:
            places = await asyncio.to_thread(_places, q.strip())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=503, detail="Busca de locais indisponível.") from exc
    return {"locais": [{"nome": item.name, "latitude": item.latitude,
                         "longitude": item.longitude} for item in places]}


@app.get("/api/v1/proximos")
async def proximos(latitude: float = Query(ge=-90, le=90),
                   longitude: float = Query(ge=-180, le=180),
                   raio_km: int = 25, periodo_h: int = 24) -> JSONResponse:
    if raio_km not in (10, 25, 50) or periodo_h not in (24, 168):
        raise HTTPException(status_code=422, detail="Distância ou período inválido.")
    source = app.state.focos_service.sources[0]
    await source.get()
    snapshot = source.data
    if snapshot is None or snapshot.reference_at is None:
        raise HTTPException(status_code=503, detail="Consulta INPE indisponível.")
    metadata, _ = source.serialize(datetime.now(timezone.utc), app.state.focos_service.max_points)
    place = SearchPlace("Local consultado", latitude, longitude)
    async with app.state.focos_service.lookup_semaphore:
        matches = await asyncio.to_thread(nearby_detections, snapshot.detections, place,
                                          raio_km, periodo_h, snapshot.reference_at)
    return JSONResponse(content={
        "total": len(matches), "raio_km": raio_km, "periodo_h": periodo_h,
        "referencia_utc": snapshot.reference_at.isoformat(),
        "estado": metadata["estado"],
        "mais_proximo_km": round(matches[0].distance_km, 1) if matches else None,
        "ultima_deteccao_utc": (max(item.detection.recorded_at for item in matches).isoformat()
                                  if matches else None),
        "limitado": len(matches) > 20,
        "deteccoes": [{
            "distancia_km": round(item.distance_km, 1),
            "estado": item.detection.state,
            "satelite": item.detection.satellite or None,
            "detectado_em_utc": item.detection.recorded_at.isoformat(),
            "latitude": item.detection.latitude,
            "longitude": item.detection.longitude,
        } for item in matches[:20]],
    })
