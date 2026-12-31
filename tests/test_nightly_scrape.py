"""Fin du scrape hebdo : fournisseur vide, output GitHub. Scrape et Supabase simulés."""
import contextlib
import io
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from alibabot.models import ScrapeSnapshot
from cron import nightly_scrape


def snapshot(**counts):
    now = datetime(2026, 1, 1)
    return ScrapeSnapshot(
        snapshot_id="test", started_at=now, finished_at=now, items=[], errors=[],
        stats={k: {"supplier_name": k, "count": n, "rejected": 0, "errors": 0, "duration_s": 0.0}
               for k, n in counts.items()},
    )


class NightlyScrapeTest(unittest.IsolatedAsyncioTestCase):
    async def run_main(self, snap, save_error=None):
        storage = mock.Mock()
        storage.save_snapshot.return_value = "uuid-test"
        storage.save_snapshot.side_effect = save_error
        storage.purge_old.return_value = {}
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as d:
            output = Path(d) / "output"
            output.touch()
            try:
                with mock.patch.object(nightly_scrape, "SupabaseStorage", return_value=storage), \
                     mock.patch.object(nightly_scrape, "run_scrapers", mock.AsyncMock(return_value=snap)), \
                     mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(output)}), \
                     contextlib.redirect_stdout(out):
                    code = await nightly_scrape.main()
            except RuntimeError:
                code = "exception"
            return code, output.read_text(), out.getvalue(), storage

    async def test_succes(self):
        code, output, out, _ = await self.run_main(snapshot(viral=5, fcs=3))
        self.assertEqual((code, output), (0, "snapshot_saved=true\n"))
        self.assertNotIn("::error", out)

    async def test_fournisseur_vide_echoue_apres_sauvegarde(self):
        code, output, out, storage = await self.run_main(snapshot(viral=0, fcs=3, deflow=0))
        self.assertEqual((code, output), (1, "snapshot_saved=true\n"))
        self.assertIn("::viral, deflow (snapshot uuid-test sauvegardé)", out)
        storage.save_snapshot.assert_called_once()
        storage.purge_old.assert_called_once()

    async def test_sauvegarde_ratee_pas_d_output(self):
        code, output, _, _ = await self.run_main(snapshot(viral=5), RuntimeError("supabase"))
        self.assertEqual((code, output), ("exception", ""))


if __name__ == "__main__":
    unittest.main()
