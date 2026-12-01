import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from unittest.mock import patch

from app.recent_fire_data import (fetch_recent_inpe, fetch_recent_nasa, parse_inpe_recent_csv,
                                  parse_nasa_viirs_csv, save_recent_observations)


class RecentFireDataTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 11, 30, 12, 6, tzinfo=timezone.utc)

    def test_inpe_ten_minute_schema_and_no_country_claim(self):
        contents = ("lat,lon,satelite,data\n"
                    "-21.846900,-63.093600,GOES-19,2026-11-30 12:00:00\n"
                    "-21.846900,-63.093600,GOES-19,2026-11-29 11:00:00\n")
        points = parse_inpe_recent_csv(contents, self.now)
        self.assertEqual(len(points), 1)
        self.assertEqual(points[0].source, "inpe_10min")
        self.assertEqual(points[0].satellite, "GOES-19")

    def test_inpe_fetch_deduplicates_and_skips_missing_slot(self):
        contents = b"lat,lon,satelite,data\n-3,-52,GOES-19,2026-11-30 12:00:00\n"

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def read(self):
                return contents

        def get(url, timeout):
            if "_1150.csv" in url:
                raise HTTPError(url, 404, "missing", {}, None)
            return Response()

        with patch("app.recent_fire_data.urlopen", side_effect=get):
            points = fetch_recent_inpe(self.now)
        self.assertEqual(len(points), 1)

    def test_nasa_viirs_keeps_sensor_and_confidence(self):
        csv = ("latitude,longitude,acq_date,acq_time,satellite,confidence\n"
               "-3,-52,2026-11-30,1200,N20,n\n"
               "-3,-52,2026-11-29,1100,N20,h\n")
        points = parse_nasa_viirs_csv(csv, self.now)
        self.assertEqual(len(points), 1)
        self.assertEqual(points[0].satellite, "N20")
        self.assertEqual(points[0].confidence, "n")

    def test_incomplete_rows_are_ignored(self):
        inpe = "lat,lon,satelite,data\n-3,-52,,2026-11-30 12:00:00\n"
        nasa = ("latitude,longitude,acq_date,acq_time,satellite,confidence\n"
                "-3,-52,2026-11-30,1200,,n\n")
        self.assertEqual(parse_inpe_recent_csv(inpe, self.now), ())
        self.assertEqual(parse_nasa_viirs_csv(nasa, self.now), ())

    def test_nasa_requires_both_viirs_feeds(self):
        contents = (b"latitude,longitude,acq_date,acq_time,satellite,confidence\n"
                    b"-3,-52,2026-11-30,1200,N20,n\n")

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def read(self):
                return contents

        with patch("app.recent_fire_data.urlopen", side_effect=[Response(), OSError("offline")]):
            with self.assertRaisesRegex(OSError, "incompleta"):
                fetch_recent_nasa(self.now)

    def test_store_replaces_one_source_without_erasing_other(self):
        inpe = parse_inpe_recent_csv(
            "lat,lon,satelite,data\n-3,-52,GOES-19,2026-11-30 12:00:00\n", self.now)
        nasa = parse_nasa_viirs_csv(
            "latitude,longitude,acq_date,acq_time,satellite,confidence\n"
            "-3,-52,2026-11-30,1200,N20,n\n", self.now)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "recent.sqlite3"
            save_recent_observations(path, "inpe_10min", inpe, self.now)
            save_recent_observations(path, "nasa_viirs", nasa, self.now)
            save_recent_observations(path, "inpe_10min", (), self.now)
            with closing(sqlite3.connect(path)) as connection:
                sources = connection.execute(
                    "SELECT source FROM recent_fire_observations").fetchall()
            self.assertEqual(sources, [("nasa_viirs",)])


if __name__ == "__main__":
    unittest.main()
