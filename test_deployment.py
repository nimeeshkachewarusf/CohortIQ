from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from fastapi.testclient import TestClient
from pipeline import build
from resilience import fixture
from run import create


class DeploymentTests(TestCase):
    def test_demo_after_csv_cleanup(self):
        with TemporaryDirectory() as folder:
            fixture(Path(folder))
            db, stats = build(folder, b"demo")
        with closing(db), TestClient(create(db, stats, demo=True)) as client:
            self.assertEqual(
                client.get("/health").json(), {"status": "ready", "demo": True}
            )
            self.assertTrue(client.get("/info").json()["demo"])
            filters = dict(
                diagnosis="44054006",
                drug="metformin",
                age=18,
                lab="4548-4",
                value=5.7,
                after=True,
            )
            self.assertEqual(
                client.post("/count", json=filters).json(), [40, 40, 40, 30, 10]
            )
