import io
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from app.fire_data import FireDetection
from app.public_lookup import SearchPlace, distance_km, nearby_detections, search_brazilian_places


class PublicLookupTests(unittest.TestCase):
    def test_search_returns_brazilian_places_and_rejects_short_query(self):
        response = io.BytesIO(b'{"results": ['
                              b'{"name":"Brasilia","admin1":"Distrito Federal",'
                              b'"country_code":"BR","latitude":-15.8,"longitude":-47.9},'
                              b'{"name":"Other","country_code":"US",'
                              b'"latitude":40,"longitude":-74}]}')
        with patch("app.public_lookup.urlopen", return_value=response) as request:
            places = search_brazilian_places(" Brasília ")
        self.assertEqual(places, (SearchPlace("Brasilia, Distrito Federal", -15.8, -47.9),))
        self.assertIn("countryCode=BR", request.call_args.args[0])
        with self.assertRaisesRegex(ValueError, "pelo menos 2"):
            search_brazilian_places("A")

    def test_cep_uses_city_center_and_labels_approximation(self):
        def response(url, timeout):
            if "viacep.com.br" in url:
                return io.BytesIO(b'{"localidade":"Sao Paulo","uf":"SP"}')
            return io.BytesIO('{"results":[{"name":"São Paulo","admin1":"Rio Grande do Norte",'
                              '"country_code":"BR","latitude":-5.8,"longitude":-37.4},'
                              '{"name":"São Paulo","admin1":"São Paulo",'
                              '"country_code":"BR","latitude":-23.55,"longitude":-46.63}]}'.encode())

        with patch("app.public_lookup.urlopen", side_effect=response) as request:
            places = search_brazilian_places("01001-000")
        self.assertEqual(places, (SearchPlace(
            "Sao Paulo, SP · centro da cidade (CEP 01001-000)", -23.55, -46.63),))
        self.assertIn("/01001000/json/", request.call_args_list[0].args[0])
        with self.assertRaisesRegex(ValueError, "8 dígitos"):
            search_brazilian_places("1234")

    def test_unknown_cep_has_no_results(self):
        with patch("app.public_lookup.urlopen", return_value=io.BytesIO(b'{"erro":true}')):
            self.assertEqual(search_brazilian_places("99999-999"), ())

    def test_nearby_uses_all_detections_and_filters_distance_and_time(self):
        now = datetime(2026, 11, 25, 12, tzinfo=timezone.utc)
        place = SearchPlace("Centro", -15.8, -47.9)
        detections = (
            FireDetection(now - timedelta(hours=1), "Centro-Oeste", "DF", "A", -15.81, -47.9),
            FireDetection(now - timedelta(hours=3), "Centro-Oeste", "DF", "B", -15.8, -47.9),
            FireDetection(now - timedelta(hours=25), "Centro-Oeste", "DF", "C", -15.8, -47.9),
            FireDetection(now - timedelta(hours=1), "Norte", "PA", "D", -1.0, -48.0),
            FireDetection(now - timedelta(hours=1), "Centro-Oeste", "DF", "E", None, None),
        )
        found = nearby_detections(detections, place, 10, 24, now)
        self.assertEqual([item.detection.satellite for item in found], ["B", "A"])
        self.assertAlmostEqual(found[0].distance_km, 0.0)
        self.assertGreater(distance_km(-15.8, -47.9, -15.81, -47.9), 1)
        self.assertEqual(len(nearby_detections(detections, place, 10, 168, now)), 3)


if __name__ == "__main__":
    unittest.main()
