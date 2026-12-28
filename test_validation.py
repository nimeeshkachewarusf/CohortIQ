import csv
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from pipeline import build
from resilience import fixture


class Validation(TestCase):
    def test_timestamp_and_text(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            fixture(root)
            with (root / "observations.csv").open("a", newline="") as f:
                writer = csv.writer(f)
                for suffix, value in [
                    ("garbage", "bad"),
                    ("T26:00:00Z", "bad"),
                    ("T12:00:00Z", ""),
                    ("T13:00:00Z", "   "),
                    ("T23:59:59.125-05:00", "good"),
                ]:
                    writer.writerow(
                        [
                            "fixture-1",
                            "2024-03-04" + suffix,
                            "123",
                            "Other",
                            value,
                            "",
                            "TEXT",
                        ]
                    )
            db, stats = build(root, b"test")
            with closing(db):
                obs = stats["observations"]
                self.assertEqual(obs["invalid date"], 3)
                self.assertEqual(obs["missing text value"], 2)
                self.assertEqual(obs["accepted"], 41)
                result = db.execute("""
                    select category, dt-displacement from observations
                    join patients using(pid) where code='123'
                """).fetchone()
                self.assertEqual((result[0], str(result[1])), ("good", "2024-03-04"))
