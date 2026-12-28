from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from fastapi.testclient import TestClient

from pipeline import build
from resilience import fixture, check, run_checks
from run import create


class ResilienceTests(TestCase):
    def test_endpoint_isolated(self):
        with TemporaryDirectory() as folder:
            fixture(Path(folder))
            db, stats = build(folder, b"test")
            with closing(db), TestClient(create(db, stats)) as client:
                client.post("/count", json={})
                before = client.get("/privacy").json()
                data = client.get("/info").json()
                report = client.post("/resilience").json()
                self.assertEqual(len(report["results"]), 14)
                self.assertTrue(all(r["passed"] for r in report["results"]))
                self.assertNotIn("fixture-", str(report))
                self.assertEqual(before, client.get("/privacy").json())
                self.assertEqual(data, client.get("/info").json())

    def test_missing_audit_detected(self):
        with TemporaryDirectory() as folder:
            baseline = fixture(Path(folder))
            db, _ = build(folder, b"test")
            with closing(db):
                db.execute("delete from audit where reason='invalid date'")
                failed = {
                    r["name"] for r in check(db, baseline, False) if not r["passed"]
                }
                self.assertEqual(failed, {"Impossible date", "Row reconciliation"})

    def test_strict(self):
        report = run_checks(True)
        self.assertEqual(report["policy"], "full partition")
        self.assertTrue(all(r["passed"] for r in report["results"]))
