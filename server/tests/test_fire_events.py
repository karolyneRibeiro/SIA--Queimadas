import sqlite3
import struct
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from app.fire_events import event_bounds, event_outlines, parse_active_events
from app.monitoring_store import load_fire_events, save_fire_events


def example_geometry():
    points = [(-50.0, -10.0), (-49.0, -10.0), (-49.0, -9.0),
              (-50.0, -9.0), (-50.0, -10.0)]
    header = b"GP\x00\x03" + struct.pack("<I4d", 4326, -50, -49, -10, -9)
    wkb = (b"\x01" + struct.pack("<II", 6, 1) + b"\x01" +
           struct.pack("<III", 3, 1, len(points)))
    return header + wkb + b"".join(struct.pack("<2d", *point) for point in points)


def example_gpkg():
    connection = sqlite3.connect(":memory:")
    connection.execute("""CREATE TABLE eventos_ativos (
        id_evento INTEGER, tipo_fogo TEXT, status_nome TEXT, data_min TEXT,
        data_max TEXT, area_ha REAL, municipios TEXT, estados TEXT,
        ultimo_foco TEXT, geom BLOB)""")
    connection.execute("INSERT INTO eventos_ativos VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (123, "Incêndio", "Ativo", "2026-11-20", "2026-11-22", 250,
                        "MUNICÍPIO", "PA", "2026-11-22T12:00:00", example_geometry()))
    data = connection.serialize()
    connection.close()
    return data


class FireEventsTests(unittest.TestCase):
    def test_reads_event_area_and_real_outer_contour(self):
        updated = datetime(2026, 11, 22, 12, tzinfo=timezone.utc)
        snapshot = parse_active_events(example_gpkg(), updated)
        self.assertEqual(len(snapshot.events), 1)
        self.assertEqual(snapshot.events[0].area_km2, 2.5)
        self.assertEqual(event_bounds(snapshot.events[0].geometry), (-9.5, -49.5))
        self.assertEqual(event_outlines(snapshot.events[0].geometry)[0][0], (-10.0, -50.0))

    def test_rejects_invalid_or_unexpected_file(self):
        updated = datetime.now(timezone.utc)
        with self.assertRaisesRegex(ValueError, "Arquivo de eventos inválido"):
            parse_active_events(b"not SQLite", updated)

    def test_latest_events_are_saved_and_loaded(self):
        snapshot = parse_active_events(example_gpkg(), datetime.now(timezone.utc))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "monitoring.sqlite3"
            save_fire_events(path, snapshot)
            self.assertEqual(load_fire_events(path), snapshot)
