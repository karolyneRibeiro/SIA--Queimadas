"""Contagens de detecções de fogo publicadas pelo Programa Queimadas do INPE."""

from __future__ import annotations

import csv
import io
import unicodedata
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import cos, radians, sin
from urllib.error import HTTPError
from urllib.request import urlopen


DAILY_URL = ("https://dataserver-coids.inpe.br/queimadas/queimadas/focos/"
             "csv/diario/Brasil/focos_diario_br_{date}.csv")
NASA_VIIRS_URL = ("https://firms.modaps.eosdis.nasa.gov/data/active_fire/noaa-20-viirs-c2/"
                  "csv/J1_VIIRS_C2_South_America_24h.csv")
NASA_VIIRS_21_URL = ("https://firms.modaps.eosdis.nasa.gov/data/active_fire/noaa-21-viirs-c2/"
                     "csv/J2_VIIRS_C2_South_America_24h.csv")
STATE_REGIONS = {
    "AC": "Norte", "AP": "Norte", "AM": "Norte", "PA": "Norte", "RO": "Norte",
    "RR": "Norte", "TO": "Norte", "AL": "Nordeste", "BA": "Nordeste",
    "CE": "Nordeste", "MA": "Nordeste", "PB": "Nordeste", "PE": "Nordeste",
    "PI": "Nordeste", "RN": "Nordeste", "SE": "Nordeste", "DF": "Centro-Oeste",
    "GO": "Centro-Oeste", "MT": "Centro-Oeste", "MS": "Centro-Oeste",
    "ES": "Sudeste", "MG": "Sudeste", "RJ": "Sudeste", "SP": "Sudeste",
    "PR": "Sul", "RS": "Sul", "SC": "Sul",
}
STATE_NAMES = {
    "ACRE": "AC", "ALAGOAS": "AL", "AMAPA": "AP", "AMAZONAS": "AM",
    "BAHIA": "BA", "CEARA": "CE", "DISTRITO FEDERAL": "DF",
    "ESPIRITO SANTO": "ES", "GOIAS": "GO", "MARANHAO": "MA",
    "MATO GROSSO": "MT", "MATO GROSSO DO SUL": "MS", "MINAS GERAIS": "MG",
    "PARA": "PA", "PARAIBA": "PB", "PARANA": "PR", "PERNAMBUCO": "PE",
    "PIAUI": "PI", "RIO DE JANEIRO": "RJ", "RIO GRANDE DO NORTE": "RN",
    "RIO GRANDE DO SUL": "RS", "RONDONIA": "RO", "RORAIMA": "RR",
    "SANTA CATARINA": "SC", "SAO PAULO": "SP", "SERGIPE": "SE",
    "TOCANTINS": "TO",
}
REGIONS = ("Norte", "Nordeste", "Centro-Oeste", "Sudeste", "Sul")


@dataclass(frozen=True)
class FirePoint:
    latitude: float
    longitude: float
    recorded_at: datetime


@dataclass(frozen=True)
class FireDetection:
    recorded_at: datetime
    region: str
    state: str
    satellite: str
    latitude: float | None
    longitude: float | None


@dataclass(frozen=True)
class FireSummary:
    last_24h: int
    last_7d: int
    by_region: dict[str, int]
    updated_at: datetime
    recent_points: tuple[FirePoint, ...] = ()
    detections: tuple[FireDetection, ...] = ()


@dataclass(frozen=True)
class NasaComparison:
    matches: int
    matched_points: tuple[FirePoint, ...]
    examined: int


def _region(state: str) -> str | None:
    normalized = "".join(char for char in unicodedata.normalize("NFKD", state.strip().upper())
                         if not unicodedata.combining(char))
    return STATE_REGIONS.get(STATE_NAMES.get(normalized, normalized))


def summarize_csv_files(files: list[str], now: datetime) -> FireSummary:
    """Conta observações distintas por ID, dentro de janelas móveis em UTC."""
    if now.tzinfo is None:
        raise ValueError("O horário atual precisa ter fuso horário.")
    now = now.astimezone(timezone.utc)
    start_7d, start_24h = now - timedelta(days=7), now - timedelta(hours=24)
    by_region: Counter[str] = Counter()
    seen: set[str] = set()
    last_24h = 0
    recent_points: list[FirePoint] = []
    detections: list[FireDetection] = []
    for contents in files:
        reader = csv.DictReader(io.StringIO(contents.lstrip("\ufeff")))
        if not reader.fieldnames or not {"id", "data_hora_gmt", "estado", "pais"} <= set(reader.fieldnames):
            raise ValueError("Arquivo de focos do INPE sem colunas esperadas.")
        for row in reader:
            if row["pais"].strip().casefold() != "brasil":
                continue
            region = _region(row["estado"])
            if region is None:
                continue
            recorded = datetime.strptime(row["data_hora_gmt"].strip(), "%Y-%m-%d %H:%M:%S").replace(
                tzinfo=timezone.utc)
            if not start_7d <= recorded <= now:
                continue
            key = row["id"].strip()
            if not key or key in seen:
                continue
            seen.add(key)
            by_region[region] += 1
            try:
                latitude = float(row["lat"])
                longitude = float(row["lon"])
                if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                    latitude = longitude = None
            except (KeyError, TypeError, ValueError):
                latitude = longitude = None
            detections.append(FireDetection(recorded, region, row["estado"].strip(),
                                            (row.get("satelite") or "").strip(),
                                            latitude, longitude))
            if recorded >= start_24h:
                last_24h += 1
                if latitude is not None and longitude is not None:
                    recent_points.append(FirePoint(latitude, longitude, recorded))
    return FireSummary(last_24h, sum(by_region.values()),
                       {region: by_region[region] for region in REGIONS}, now,
                       tuple(recent_points),
                       tuple(sorted(detections, key=lambda item: item.recorded_at, reverse=True)))


def fetch_fire_summary(now: datetime | None = None) -> FireSummary:
    """Busca os oito dias civis que cobrem integralmente as últimas 168 horas."""
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    files = []
    for days_ago in range(8):
        day = now.date() - timedelta(days=days_ago)
        url = DAILY_URL.format(date=day.strftime("%Y%m%d"))
        try:
            with urlopen(url, timeout=15) as response:
                files.append(response.read().decode("utf-8-sig"))
        except HTTPError as exc:
            exc.close()
            if days_ago != 0 or exc.code != 404:
                raise
    return summarize_csv_files(files, now)


def compare_nasa_csv(contents: str, inpe_points: tuple[FirePoint, ...],
                     now: datetime) -> NasaComparison:
    """Conta pontos VIIRS da NASA próximos (5 km, 2 h) de observações do INPE."""
    reader = csv.DictReader(io.StringIO(contents.lstrip("\ufeff")))
    required = {"latitude", "longitude", "acq_date", "acq_time"}
    if not reader.fieldnames or not required <= set(reader.fieldnames):
        raise ValueError("Arquivo NASA FIRMS sem colunas esperadas.")
    grid: dict[tuple[int, int], list[FirePoint]] = {}
    for point in inpe_points:
        cell = (int(point.latitude * 10), int(point.longitude * 10))
        grid.setdefault(cell, []).append(point)
    matched: list[FirePoint] = []
    examined = 0
    for row in reader:
        latitude, longitude = float(row["latitude"]), float(row["longitude"])
        recorded = datetime.strptime(row["acq_date"] + row["acq_time"].zfill(4),
                                     "%Y-%m-%d%H%M").replace(tzinfo=timezone.utc)
        if not now - timedelta(hours=24) <= recorded <= now:
            continue
        examined += 1
        lat_cell, lon_cell = int(latitude * 10), int(longitude * 10)
        nearby = (point for lat_offset in (-1, 0, 1) for lon_offset in (-1, 0, 1)
                  for point in grid.get((lat_cell + lat_offset, lon_cell + lon_offset), ()))
        if any(abs((point.recorded_at - recorded).total_seconds()) <= 7200 and
               (point.latitude - latitude) ** 2 * 111 ** 2 +
               (point.longitude - longitude) ** 2 * (111 * cos(radians(latitude))) ** 2 <= 25
               for point in nearby):
            matched.append(FirePoint(latitude, longitude, recorded))
    return NasaComparison(len(matched), tuple(matched), examined)


def fetch_nasa_comparison(inpe_points: tuple[FirePoint, ...], now: datetime) -> NasaComparison:
    matches: list[FirePoint] = []
    examined = 0
    errors: list[Exception] = []
    for url in (NASA_VIIRS_URL, NASA_VIIRS_21_URL):
        try:
            with urlopen(url, timeout=15) as response:
                contents = response.read().decode("utf-8-sig")
            comparison = compare_nasa_csv(contents, inpe_points, now)
        except (OSError, UnicodeError, ValueError) as exc:
            errors.append(exc)
            continue
        matches.extend(comparison.matched_points)
        examined += comparison.examined
    if errors:
        raise OSError(f"NASA VIIRS incompleta: {errors[0]}")
    return NasaComparison(len(matches), tuple(matches), examined)


def sample_points(points: tuple[FirePoint, ...], limit: int = 120) -> tuple[FirePoint, ...]:
    """Reduz apenas os marcadores visuais, sem alterar as contagens."""
    if limit <= 0:
        return ()
    if len(points) <= limit:
        return points
    return tuple(points[index * len(points) // limit] for index in range(limit))


def selected_focus_area(points: tuple[FirePoint, ...]) -> tuple[float, tuple[FirePoint, ...]] | None:
    """Área aproximada do fecho convexo dos focos; não mede área queimada."""
    unique = {(point.longitude, point.latitude): point for point in points}
    if len(unique) < 3:
        return None
    ordered = sorted(unique)

    def cross(origin: tuple[float, float], first: tuple[float, float],
              second: tuple[float, float]) -> float:
        return ((first[0] - origin[0]) * (second[1] - origin[1]) -
                (first[1] - origin[1]) * (second[0] - origin[0]))

    lower: list[tuple[float, float]] = []
    upper: list[tuple[float, float]] = []
    for coordinate in ordered:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], coordinate) <= 0:
            lower.pop()
        lower.append(coordinate)
    for coordinate in reversed(ordered):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], coordinate) <= 0:
            upper.pop()
        upper.append(coordinate)
    hull = lower[:-1] + upper[:-1]
    if len(hull) < 3:
        return None
    spherical_sum = sum(
        (radians(hull[(index + 1) % len(hull)][0]) - radians(longitude)) *
        (2 + sin(radians(latitude)) + sin(radians(hull[(index + 1) % len(hull)][1])))
        for index, (longitude, latitude) in enumerate(hull))
    area_km2 = abs(spherical_sum) * 6371.0088 ** 2 / 2
    return area_km2, tuple(unique[coordinate] for coordinate in hull)


def nearby_focus_area(focus: FirePoint, points: tuple[FirePoint, ...],
                      radius_km: float = 10, hours: float = 6,
                      ) -> tuple[float, tuple[FirePoint, ...], int] | None:
    """Delimita focos próximos no espaço e no tempo; não estima área queimada."""
    nearby = tuple(point for point in points
                   if abs((point.recorded_at - focus.recorded_at).total_seconds()) <= hours * 3600
                   and ((point.latitude - focus.latitude) * 111.195) ** 2
                   + ((point.longitude - focus.longitude) * 111.195 *
                      cos(radians((point.latitude + focus.latitude) / 2))) ** 2
                   <= radius_km ** 2)
    result = selected_focus_area(nearby)
    return (*result, len(nearby)) if result is not None else None


def filter_detections(detections: tuple[FireDetection, ...], now: datetime,
                      hours: int = 168, region: str | None = None) -> tuple[FireDetection, ...]:
    cutoff = now - timedelta(hours=hours)
    return tuple(item for item in detections
                 if item.recorded_at >= cutoff and (region is None or item.region == region))


def detections_csv(detections: tuple[FireDetection, ...]) -> bytes:
    """Exporta exatamente os registros filtrados, em UTF-8 com BOM para planilhas."""
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("data_hora_utc", "regiao", "estado", "satelite", "latitude", "longitude"))

    def safe_text(value: str) -> str:
        return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value

    for item in detections:
        writer.writerow((item.recorded_at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                         safe_text(item.region), safe_text(item.state), safe_text(item.satellite),
                         item.latitude if item.latitude is not None else "",
                         item.longitude if item.longitude is not None else ""))
    return output.getvalue().encode("utf-8-sig")
