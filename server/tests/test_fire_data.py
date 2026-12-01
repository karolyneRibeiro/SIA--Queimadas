import csv
import io
import unittest
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from unittest.mock import patch

from app.fire_data import (FirePoint, compare_nasa_csv, detections_csv, fetch_fire_summary,
                           fetch_nasa_comparison,
                           filter_detections, nearby_focus_area, sample_points, selected_focus_area,
                           summarize_csv_files)


HEADER = "id,lat,lon,data_hora_gmt,satelite,municipio,estado,pais\n"


class FireDataTests(unittest.TestCase):
    def test_selected_focus_area_requires_three_non_collinear_points(self):
        now = datetime(2026, 11, 21, 12, tzinfo=timezone.utc)
        points = tuple(FirePoint(latitude, longitude, now) for latitude, longitude in
                       ((0, 0), (0, 1), (1, 1), (1, 0)))
        self.assertIsNone(selected_focus_area(points[:2]))
        self.assertIsNone(selected_focus_area((points[0], points[0], points[1])))
        result = selected_focus_area(points)
        self.assertIsNotNone(result)
        area, hull = result
        self.assertAlmostEqual(area, 12363.7, delta=20)
        self.assertEqual(len(hull), 4)
        self.assertAlmostEqual(selected_focus_area(tuple(reversed(points)))[0], area)

    def test_one_focus_uses_nearby_observations_and_excludes_distant_or_old_ones(self):
        now = datetime(2026, 11, 21, 12, tzinfo=timezone.utc)
        focus = FirePoint(-3.0, -52.0, now)
        nearby = (focus, FirePoint(-3.0, -51.99, now), FirePoint(-2.99, -52.0, now))
        distant = FirePoint(-3.5, -52.0, now)
        old = FirePoint(-3.0, -52.01, now - timedelta(hours=7))
        result = nearby_focus_area(focus, (*nearby, distant, old))
        self.assertIsNotNone(result)
        self.assertEqual(result[2], 3)
        self.assertGreater(result[0], 0)
        self.assertIsNone(nearby_focus_area(focus, (focus, distant, old)))

    def test_counts_moving_windows_and_regions_without_duplicate_ids(self):
        now = datetime(2026, 11, 21, 12, tzinfo=timezone.utc)
        contents = HEADER + "\n".join([
            "a,0,0,2026-11-21 11:00:00,GOES-19,X,PARÁ,Brasil",
            "b,0,0,2026-11-20 11:00:00,AQUA,X,GOIÁS,Brasil",
            "c,0,0,2026-11-15 12:00:00,AQUA,X,SÃO PAULO,Brasil",
            "old,0,0,2026-11-14 11:00:00,AQUA,X,PARÁ,Brasil",
            "other,0,0,2026-11-21 11:00:00,AQUA,X,PARÁ,Peru",
        ]) + "\n"
        result = summarize_csv_files([contents, HEADER +
                                      "a,0,0,2026-11-21 11:00:00,GOES-19,X,PARÁ,Brasil\n"], now)
        self.assertEqual(result.last_24h, 1)
        self.assertEqual(result.last_7d, 3)
        self.assertEqual(result.by_region["Norte"], 1)
        self.assertEqual(result.by_region["Centro-Oeste"], 1)
        self.assertEqual(result.by_region["Sudeste"], 1)
        self.assertEqual(len(result.detections), 3)
        self.assertEqual(result.detections[0].region, "Norte")
        self.assertEqual(len(filter_detections(result.detections, now, 24)), 1)
        self.assertEqual(len(filter_detections(result.detections, now, region="Centro-Oeste")), 1)
        rows = list(csv.DictReader(io.StringIO(detections_csv(result.detections).decode("utf-8-sig"))))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["regiao"], "Norte")

    def test_csv_escapes_spreadsheet_formulas(self):
        now = datetime(2026, 11, 21, 12, tzinfo=timezone.utc)
        result = summarize_csv_files([HEADER +
                                      "a,0,0,2026-11-21 11:00:00,=HYPERLINK(1),X,GO,BRASIL\n"], now)
        rows = list(csv.DictReader(io.StringIO(detections_csv(result.detections).decode("utf-8-sig"))))
        self.assertEqual(rows[0]["satelite"], "'=HYPERLINK(1)")

    def test_rejects_unexpected_csv_instead_of_showing_zero(self):
        with self.assertRaisesRegex(ValueError, "colunas esperadas"):
            summarize_csv_files(["<html>Unavailable</html>"],
                                datetime(2026, 11, 21, tzinfo=timezone.utc))

    def test_fetches_all_calendar_days_covered_by_seven_day_window(self):
        now = datetime(2026, 11, 21, 12, tzinfo=timezone.utc)
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def read(self):
                return HEADER.encode()

        with patch("app.fire_data.urlopen", return_value=Response()) as fetch:
            result = fetch_fire_summary(now)
        self.assertEqual(fetch.call_count, 8)
        self.assertIn("20261121.csv", fetch.call_args_list[0].args[0])
        self.assertIn("20261114.csv", fetch.call_args_list[-1].args[0])
        self.assertEqual(result.last_7d, 0)

    def test_missing_current_day_does_not_hide_complete_previous_days(self):
        now = datetime(2026, 11, 21, 1, tzinfo=timezone.utc)
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def read(self):
                return HEADER.encode()

        def get(url, timeout):
            if "20261121.csv" in url:
                raise HTTPError(url, 404, "missing", {}, None)
            return Response()

        with patch("app.fire_data.urlopen", side_effect=get):
            result = fetch_fire_summary(now)
        self.assertEqual(result.last_7d, 0)

    def test_nasa_comparison_requires_nearby_point_and_similar_time(self):
        now = datetime(2026, 11, 21, 12, tzinfo=timezone.utc)
        inpe = (FirePoint(-3.0, -52.0, now),)
        csv_data = ("latitude,longitude,acq_date,acq_time\n"
                    "-3.01,-52.01,2026-11-21,1200\n"
                    "-5.0,-52.0,2026-11-21,1200\n"
                    "-3.01,-52.01,2026-11-21,0800\n")
        result = compare_nasa_csv(csv_data, inpe, now)
        self.assertEqual(result.examined, 3)
        self.assertEqual(result.matches, 1)
        self.assertEqual(len(result.matched_points), 1)

    def test_nasa_comparison_reports_missing_satellite_feed(self):
        now = datetime(2026, 11, 21, 12, tzinfo=timezone.utc)

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def read(self):
                return b"latitude,longitude,acq_date,acq_time\n"

        with patch("app.fire_data.urlopen", side_effect=[Response(), OSError("offline")]):
            with self.assertRaisesRegex(OSError, "incompleta"):
                fetch_nasa_comparison((), now)

    def test_map_sample_does_not_change_source_sequence(self):
        now = datetime(2026, 11, 21, tzinfo=timezone.utc)
        points = tuple(FirePoint(float(i), 0, now) for i in range(20))
        self.assertEqual(len(sample_points(points, 5)), 5)
        self.assertEqual(points[0], sample_points(points, 5)[0])
        self.assertEqual(len(points), 20)


if __name__ == "__main__":
    unittest.main()
