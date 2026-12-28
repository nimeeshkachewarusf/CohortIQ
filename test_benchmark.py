from contextlib import closing
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from pipeline import build
from resilience import fixture
from run import create


class BenchmarkTests(TestCase):
    def setUp(self):
        with TemporaryDirectory() as folder:
            fixture(Path(folder))
            db, stats = build(folder, b"test")
        self.enterContext(closing(db))
        self.client = self.enterContext(TestClient(create(db, stats)))

    @patch("benchmark.SIZES", (20, 40))
    def test_samples_and_isolation(self):
        self.client.post("/count", json={})
        before = self.client.get("/privacy").json()
        runs = self.client.post("/benchmark").json()["runs"]
        self.assertEqual([r["rows"] for r in runs], [200, 400])
        for row in runs:
            samples = row["samples_ms"]
            self.assertEqual(len(samples), 20)
            self.assertEqual(row["median_ms"], median(samples))
            self.assertEqual(row["p95_ms"], sorted(samples)[18])
            self.assertGreater(row["rows_per_second"], 0)
        self.assertEqual(self.client.get("/privacy").json(), before)

    def test_failure_releases_lock(self):
        with patch("run.benchmark", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.client.post("/benchmark")
        with patch("run.benchmark", return_value={}):
            self.assertEqual(self.client.post("/benchmark").status_code, 200)
