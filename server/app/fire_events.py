"""Eventos de fogo provisórios publicados pelo Programa Queimadas do INPE."""

from __future__ import annotations

import sqlite3
import struct
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from math import isfinite
from urllib.request import Request, urlopen


ACTIVE_EVENTS_URL = ("https://dataserver-coids.inpe.br/queimadas/queimadas/"
                     "eventos/ativos/eventos_ativos.gpkg")
MAX_DOWNLOAD_BYTES = 40_000_000
EVENT_COLUMNS = ("id_evento", "tipo_fogo", "status_nome", "data_min", "data_max",
                 "area_ha", "municipios", "estados", "ultimo_foco", "geom")
TYPE_NAMES = {"Inc�ndio": "Incêndio", "Poss�vel in�cio de inc�ndio": "Possível início de incêndio",
              "Atividade Antr�pica": "Atividade Antrópica"}


@dataclass(frozen=True)
class FireEvent:
    event_id: int
    fire_type: str
    status: str
    started_at: str
    last_seen_at: str
    area_km2: float | None
    municipalities: str
    states: str
    last_focus_at: str | None
    geometry: bytes | None


@dataclass(frozen=True)
class FireEventsSnapshot:
    updated_at: datetime
    events: tuple[FireEvent, ...]

    @property
    def estimated_area_km2(self) -> float:
        return sum(event.area_km2 or 0 for event in self.events)


def parse_active_events(data: bytes, updated_at: datetime) -> FireEventsSnapshot:
    """Lê os eventos e a área informada pelo GPKG; não infere incêndios de focos."""
    if updated_at.tzinfo is None:
        raise ValueError("A data da fonte precisa ter fuso horário.")
    if len(data) > MAX_DOWNLOAD_BYTES or not data.startswith(b"SQLite format 3\x00"):
        raise ValueError("Arquivo de eventos inválido ou grande demais.")
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.deserialize(data)
        columns = {row[1] for row in connection.execute("PRAGMA table_info(eventos_ativos)")}
        if not set(EVENT_COLUMNS) <= columns:
            raise ValueError("Arquivo de eventos sem colunas esperadas.")
        connection.row_factory = sqlite3.Row
        events = []
        for row in connection.execute("SELECT " + ", ".join(EVENT_COLUMNS) +
                                      " FROM eventos_ativos ORDER BY id_evento"):
            try:
                event_id = int(row["id_evento"])
                area_ha = float(row["area_ha"]) if row["area_ha"] is not None else None
                if area_ha is not None and (not isfinite(area_ha) or area_ha < 0):
                    area_ha = None
            except (TypeError, ValueError):
                continue
            fire_type = str(row["tipo_fogo"] or "Não classificado")
            events.append(FireEvent(
                event_id, TYPE_NAMES.get(fire_type, fire_type),
                str(row["status_nome"] or "Não informado"), str(row["data_min"] or ""),
                str(row["data_max"] or ""), area_ha / 100 if area_ha is not None else None,
                str(row["municipios"] or ""), str(row["estados"] or ""),
                str(row["ultimo_foco"]) if row["ultimo_foco"] else None,
                row["geom"] if isinstance(row["geom"], bytes) else None,
            ))
    return FireEventsSnapshot(updated_at.astimezone(timezone.utc), tuple(events))


def fetch_active_events() -> FireEventsSnapshot:
    request = Request(ACTIVE_EVENTS_URL, headers={"User-Agent": "sia-queimadas/1.0"})
    with urlopen(request, timeout=45) as response:
        if int(response.headers.get("Content-Length", "0")) > MAX_DOWNLOAD_BYTES:
            raise ValueError("Arquivo de eventos grande demais.")
        data = response.read(MAX_DOWNLOAD_BYTES + 1)
        modified = response.headers.get("Last-Modified")
    updated_at = parsedate_to_datetime(modified) if modified else datetime.now(timezone.utc)
    return parse_active_events(data, updated_at)


def event_bounds(geometry: bytes | None) -> tuple[float, float] | None:
    """Centro da envoltória do GPKG em latitude/longitude."""
    if not geometry or len(geometry) < 40 or geometry[:2] != b"GP":
        return None
    flags = geometry[3]
    if (flags >> 1) & 7 != 1:
        return None
    byte_order = "<" if flags & 1 else ">"
    if struct.unpack_from(byte_order + "I", geometry, 4)[0] != 4326:
        return None
    min_lon, max_lon, min_lat, max_lat = struct.unpack_from(byte_order + "4d", geometry, 8)
    if not all(isfinite(value) for value in (min_lon, max_lon, min_lat, max_lat)):
        return None
    if not (-180 <= min_lon <= max_lon <= 180 and -90 <= min_lat <= max_lat <= 90):
        return None
    return ((min_lat + max_lat) / 2, (min_lon + max_lon) / 2)


def event_outlines(geometry: bytes | None, max_parts: int = 20) -> tuple[tuple[tuple[float, float], ...], ...]:
    """Extrai contornos exteriores do MultiPolygon GPKG para prévia no mapa."""
    if event_bounds(geometry) is None or geometry is None:
        return ()
    offset = 40
    try:
        byte_order = "<" if geometry[offset] == 1 else ">"
        geom_type, count = struct.unpack_from(byte_order + "II", geometry, offset + 1)
        if geom_type != 6 or count > 100_000:
            return ()
        offset += 9
        outlines = []
        for _ in range(count):
            byte_order = "<" if geometry[offset] == 1 else ">"
            geom_type, rings = struct.unpack_from(byte_order + "II", geometry, offset + 1)
            if geom_type != 3 or rings > 100_000:
                return ()
            offset += 9
            for ring_index in range(rings):
                points = struct.unpack_from(byte_order + "I", geometry, offset)[0]
                offset += 4
                if points > 1_000_000 or offset + points * 16 > len(geometry):
                    return ()
                if ring_index == 0 and len(outlines) < max_parts:
                    stride = max(1, points // 400)
                    outline = tuple((lat, lon) for lon, lat in
                                    (struct.unpack_from(byte_order + "2d", geometry, offset + index * 16)
                                     for index in range(0, points, stride))
                                    if -90 <= lat <= 90 and -180 <= lon <= 180)
                    if len(outline) >= 3:
                        outlines.append(outline)
                offset += points * 16
        return tuple(outlines)
    except (IndexError, struct.error):
        return ()
