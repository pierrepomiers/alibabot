"""/health et keep-alive Supabase. Aucun appel réseau : httpx.get est simulé."""
import contextlib
import io
import os
import threading
import time
import unittest
from unittest import mock

import httpx
from fastapi.testclient import TestClient

from api import keepalive
from api.main import app

KEY = "cle-secrete-de-test"
ENV = {"SUPABASE_URL": "https://exemple.supabase.co/", "SUPABASE_SERVICE_ROLE_KEY": KEY}


class SyncThread:
    """Exécute le ping immédiatement, pour des tests déterministes."""

    def __init__(self, target, daemon):
        self.target = target

    def start(self):
        self.target()


class KeepaliveTest(unittest.TestCase):
    def setUp(self):
        keepalive._next_ping = 0.0
        self.now = 1_000_000.0
        self.out = io.StringIO()
        self.client = TestClient(app)
        self.get = mock.Mock(return_value=httpx.Response(200))
        for p in (mock.patch.dict(os.environ, ENV), mock.patch.object(keepalive.httpx, "get", self.get)):
            p.start()
            self.addCleanup(p.stop)

    def sync(self):
        """Horloge simulée + thread synchrone."""
        for p in (
            mock.patch.object(keepalive.time, "monotonic", lambda: self.now),
            mock.patch.object(keepalive.threading, "Thread", SyncThread),
        ):
            p.start()
            self.addCleanup(p.stop)

    def tick(self, seconds=0):
        self.now += seconds
        with contextlib.redirect_stdout(self.out):
            keepalive.maybe_ping_supabase()

    def test_requete(self):
        self.sync()
        self.tick()
        args, kwargs = self.get.call_args
        self.assertEqual(args[0], "https://exemple.supabase.co/rest/v1/catalog_snapshots?select=id&limit=1")
        self.assertEqual(kwargs["headers"], {"apikey": KEY, "Authorization": f"Bearer {KEY}"})
        self.assertFalse(kwargs["follow_redirects"])

    def test_six_heures_apres_un_succes(self):
        self.sync()
        self.tick()
        self.tick(6 * 3600 - 1)
        self.assertEqual(self.get.call_count, 1)
        self.tick(1)
        self.assertEqual(self.get.call_count, 2)

    def test_quinze_minutes_apres_un_echec(self):
        self.sync()
        for echec in ({"return_value": httpx.Response(500)}, {"side_effect": httpx.ConnectTimeout("x")}):
            with self.subTest(echec):
                keepalive._next_ping = 0.0
                self.get.reset_mock(return_value=True, side_effect=True)
                self.get.configure_mock(**echec)
                self.tick()
                self.tick(15 * 60 - 1)
                self.assertEqual(self.get.call_count, 1)
                self.tick(1)
                self.assertEqual(self.get.call_count, 2)

    def test_cle_jamais_loguee(self):
        self.sync()
        self.get.side_effect = RuntimeError(f"Bearer {KEY}")
        self.tick()
        self.get.side_effect = None
        self.get.return_value = httpx.Response(401, text=KEY)
        self.tick(15 * 60)
        self.assertIn("RuntimeError", self.out.getvalue())
        self.assertIn("HTTP 401", self.out.getvalue())
        self.assertNotIn(KEY, self.out.getvalue())

    def test_variables_absentes(self):
        self.sync()
        with mock.patch.dict(os.environ, {"SUPABASE_SERVICE_ROLE_KEY": ""}):
            with contextlib.redirect_stdout(self.out):
                self.assertEqual(self.client.get("/health").status_code, 200)
        self.get.assert_not_called()

    def test_health_200_si_supabase_en_panne(self):
        self.sync()
        self.get.side_effect = httpx.ConnectError("x")
        with contextlib.redirect_stdout(self.out):
            r = self.client.get("/health")
            self.assertEqual((r.status_code, r.json()), (200, {"status": "ok", "service": "alibabot-api"}))
            self.assertEqual(self.client.head("/health").status_code, 200)

    def test_health_n_attend_pas_et_un_seul_ping_simultane(self):
        started, release, done = threading.Event(), threading.Event(), threading.Event()

        def slow(*a, **k):
            started.set()
            release.wait(10)
            return httpx.Response(200)

        real_job = keepalive._ping_job

        def job():
            real_job()
            done.set()

        self.get.side_effect = slow
        with mock.patch.object(keepalive, "_ping_job", job), contextlib.redirect_stdout(self.out):
            t0 = time.perf_counter()
            codes = [self.client.get("/health").status_code for _ in range(5)]
            callers = [threading.Thread(target=keepalive.maybe_ping_supabase) for _ in range(20)]
            for c in callers:
                c.start()
            for c in callers:
                c.join()
            elapsed = time.perf_counter() - t0
            self.assertTrue(started.wait(5))
            self.assertFalse(done.is_set())  # Supabase n'a toujours pas répondu
            release.set()
            self.assertTrue(done.wait(5))
        self.assertEqual(codes, [200] * 5)
        self.assertLess(elapsed, 5)
        self.assertEqual(self.get.call_count, 1)


if __name__ == "__main__":
    unittest.main()
