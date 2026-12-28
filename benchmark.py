"""Bounded, independent synthetic workload for the performance dashboard."""

import csv
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

import duckdb

from pipeline import build
from research import Filters, cohorts

SIZES = (1000, 5000, 10000)
STUDY = Filters(
    diagnosis="44054006",
    drug="metformin",
    age=18,
    lab="4548-4",
    after=True,
    window=30,
    readings=2,
)


def generate(folder, size):
    def write(name, header, rows):
        with (folder / (name + ".csv")).open("w", newline="", encoding="utf8") as f:
            writer = csv.writer(f)
            writer.writerow(header.split(","))
            writer.writerows(rows)

    ids = [f"bench-{i}" for i in range(size)]
    write("patients", "Id,BIRTHDATE", ((p, "1980-01-01") for p in ids))
    fields = "PATIENT,START,CODE,DESCRIPTION"
    write(
        "conditions", fields, ((p, "2023-01-01", "44054006", "Diabetes") for p in ids)
    )
    write(
        "medications", fields, ((p, "2024-01-01", "860975", "Metformin") for p in ids)
    )
    write(
        "observations",
        "PATIENT,DATE,CODE,DESCRIPTION,VALUE,UNITS,TYPE",
        (
            (p, f"2024-01-0{day}", "4548-4", "HbA1c", 7 if i % 2 else 5, "%", "numeric")
            for i, p in enumerate(ids)
            for day in range(2, 9)
        ),
    )


def measure(size):
    with TemporaryDirectory() as folder:
        generate(Path(folder), size)
        start = perf_counter()
        db, stats = build(folder, b"synthetic-benchmark")
        seconds = perf_counter() - start
        with closing(db):
            rows = sum(s.get("accepted", 0) for s in stats.values())
            if rows != size * 10:
                raise RuntimeError("Unexpected accepted row count")
            samples = []
            for i in range(21):
                start = perf_counter()
                result = cohorts(db, STUDY)
                elapsed = (perf_counter() - start) * 1000
                if len(result[-1]) != size // 2:
                    raise RuntimeError("Unexpected synthetic cohort")
                if i:
                    samples.append(elapsed)
            return dict(
                patients=size,
                rows=rows,
                build_seconds=seconds,
                rows_per_second=round(rows / seconds),
                median_ms=median(samples),
                p95_ms=sorted(samples)[18],
                samples_ms=samples,
            )


def benchmark():
    return dict(
        started=datetime.now(timezone.utc).isoformat(),
        duckdb=duckdb.__version__,
        filters=STUDY.model_dump(),
        runs=[measure(size) for size in SIZES],
    )
