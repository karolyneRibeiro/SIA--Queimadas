import asyncio
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import httpx

from app.public_api import PublicFocosService, app


def point(source="inpe"):
    return {"latitude": -15.0, "longitude": -47.0,
            "detectado_em_utc": datetime.now(timezone.utc).isoformat(),
            "fonte": source, "satelite": "TESTE"}


class PublicApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.original = app.state.focos_service
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                        base_url="http://testserver")

    async def asyncTearDown(self):
        app.state.focos_service = self.original
        await self.client.aclose()

    async def test_health_is_local_and_no_operational_routes(self):
        self.assertEqual((await self.client.get("/health")).json(), {"status": "ok"})
        self.assertEqual((await self.client.post("/api/alerts")).status_code, 404)
        self.assertEqual((await self.client.get("/api/status")).status_code, 404)

    async def test_valid_empty_result_is_200(self):
        app.state.focos_service = PublicFocosService(lambda: (), lambda: ())
        response = await self.client.get("/api/v1/focos")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["pontos"], [])
        self.assertEqual(response.json()["fontes"]["inpe"]["estado"], "atual")

    async def test_partial_result_keeps_other_source(self):
        def fail():
            raise OSError("fonte indisponível")
        app.state.focos_service = PublicFocosService(fail, lambda: (point("nasa_viirs"),))
        response = await self.client.get("/api/v1/focos")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["fontes"]["inpe"]["estado"], "indisponivel")
        self.assertEqual(len(response.json()["pontos"]), 1)

    async def test_both_failed_without_cache_return_503_and_retry_is_delayed(self):
        calls = 0

        def fail():
            nonlocal calls
            calls += 1
            raise OSError("https://secret.example/key")

        app.state.focos_service = PublicFocosService(fail, fail, retry_seconds=60)
        first = await self.client.get("/api/v1/focos")
        second = await self.client.get("/api/v1/focos")
        self.assertEqual(first.status_code, 503)
        self.assertEqual(second.status_code, 503)
        self.assertEqual(calls, 2)
        self.assertNotIn("secret.example", first.text)

    async def test_40_parallel_requests_share_one_collection_per_source(self):
        calls = {"inpe": 0, "nasa": 0}

        def fetch(name):
            calls[name] += 1
            import time
            time.sleep(0.05)
            return (point("inpe" if name == "inpe" else "nasa_viirs"),)

        app.state.focos_service = PublicFocosService(
            lambda: fetch("inpe"), lambda: fetch("nasa"))
        responses = await asyncio.gather(*(self.client.get("/api/v1/focos") for _ in range(40)))
        self.assertTrue(all(response.status_code == 200 for response in responses))
        self.assertEqual(calls, {"inpe": 1, "nasa": 1})

    async def test_failed_refresh_preserves_last_valid_points(self):
        calls = 0

        def fetch():
            nonlocal calls
            calls += 1
            if calls > 1:
                raise OSError("offline")
            return (point(),)

        service = PublicFocosService(fetch, lambda: (), refresh_seconds=1)
        app.state.focos_service = service
        self.assertEqual((await self.client.get("/api/v1/focos")).status_code, 200)
        service.sources[0].next_attempt_at = 0
        await self.client.get("/api/v1/focos")
        await service.sources[0].task
        response = await self.client.get("/api/v1/focos")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["fontes"]["inpe"]["estado"], "desatualizado")
        self.assertEqual(len(response.json()["pontos"]), 1)

    async def test_limit_is_disclosed_and_cors_local(self):
        app.state.focos_service = PublicFocosService(lambda: (point(), point()), lambda: (),
                                                      max_points=1)
        response = await self.client.get("/api/v1/focos",
                                         headers={"Origin": "http://127.0.0.1:8080"})
        self.assertEqual(response.headers["access-control-allow-origin"], "http://127.0.0.1:8080")
        self.assertTrue(response.json()["limitado"])
        self.assertTrue(response.json()["fontes"]["inpe"]["limitado"])
        self.assertEqual(len(response.json()["pontos"]), 1)


if __name__ == "__main__":
    unittest.main()
