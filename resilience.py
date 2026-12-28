"""Fixed synthetic challenges using the Coherent schema. No live database access."""

import csv
from contextlib import closing
from pathlib import Path
from secrets import token_bytes
from tempfile import TemporaryDirectory
from time import perf_counter

from fastapi import HTTPException

from pipeline import build
from research import Filters, Guard, cohorts


# Each mutation changes one field of a valid observation, or repeats it exactly.
MUTATIONS = [
    (
        "Impossible date",
        "Change the test date to February 30.",
        {"DATE": "2024-02-30"},
        "invalid date",
    ),
    (
        "Unknown patient",
        "Reference a patient absent from the patient file.",
        {"PATIENT": "absent"},
        "unknown patient",
    ),
    (
        "Wrong unit",
        "Report HbA1c in kg instead of percent.",
        {"UNITS": "kg"},
        "unsupported unit",
    ),
    (
        "Missing identifier",
        "Leave the patient reference blank.",
        {"PATIENT": ""},
        "missing identifier",
    ),
    (
        "Malformed number",
        "Enter six in a numeric result field.",
        {"VALUE": "six"},
        "invalid number",
    ),
    ("Missing test code", "Remove the LOINC code.", {"CODE": ""}, "missing concept"),
    (
        "Duplicate observation",
        "Repeat a complete, valid observation row.",
        {},
        "duplicate",
    ),
]


def fixture(folder):
    def write(name, header, rows):
        with (folder / (name + ".csv")).open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(header.split(","))
            writer.writerows(rows)

    # Four groups of ten. Only the first group meets all study criteria.
    ids = [f"fixture-{i}" for i in range(40)]
    write(
        "patients",
        "Id,BIRTHDATE",
        [(p, "2006-03-01" if i < 30 else "2006-03-02") for i, p in enumerate(ids)],
    )
    write(
        "conditions",
        "PATIENT,START,CODE,DESCRIPTION",
        [(p, "2024-04-01", "44054006", "Diabetes") for p in ids],
    )
    write(
        "medications",
        "PATIENT,START,CODE,DESCRIPTION",
        [(p, "2024-03-01T09:00:00Z", "860975", "Metformin") for p in ids],
    )
    header = "PATIENT,DATE,CODE,DESCRIPTION,VALUE,UNITS,TYPE"
    rows = []
    for i, p in enumerate(ids):
        date = "2024-03-01T23:59:00Z" if 10 <= i < 20 else "2024-03-02"
        value = "5.7" if 20 <= i < 30 else "6.0" if i == 9 else "7.0"
        rows.append([p, date, "4548-4", "HbA1c", value, "%", "numeric"])
    base = dict(zip(header.split(","), rows[0]))
    for _, _, change, _ in MUTATIONS:
        rows.append(list((base | change).values()))
    write("observations", header, rows)
    return len(ids)


def check(db, baseline, strict):
    results = []

    def record(category, name, challenge, expected, actual):
        results.append(
            dict(
                category=category,
                name=name,
                challenge=challenge,
                expected=expected,
                actual=actual,
                passed=actual == expected,
            )
        )

    reasons = dict(
        db.execute(
            "select record_no,reason from audit where source='observations'"
        ).fetchall()
    )
    for n, (title, detail, _, reason) in enumerate(MUTATIONS, baseline + 1):
        record(
            "Validation", title, detail, reason, reasons.get(n, "No rejection logged")
        )
    ok = db.execute("select count(*) from observations").fetchone()[
        0
    ] == baseline and len(reasons) == len(MUTATIONS)
    record(
        "Validation",
        "Row reconciliation",
        "Check accepted rows and audit entries against the input file.",
        "Balanced",
        "Balanced" if ok else "Mismatch",
    )

    f = Filters(
        diagnosis="44054006", drug="metformin", age=18, lab="4548-4", after=True
    )
    steps = cohorts(db, f)

    def boundary(name, detail, changes, control_sql):
        alternate = cohorts(db, f.model_copy(update=changes))[-1]
        controls = {row[0] for row in db.execute(control_sql).fetchall()}
        valid = (
            len(controls) == 10
            and steps[-1] < alternate
            and alternate - steps[-1] == controls
        )
        record(
            "Study logic",
            name,
            detail,
            "Only the control group added",
            "Only the control group added" if valid else "Unexpected membership",
        )

    boundary(
        "Same calendar day",
        "Allow tests on any date, including later on the prescription day.",
        {"after": False},
        "select pid from observations join rx using(pid,dt)",
    )
    boundary(
        "Exact threshold",
        "Change HbA1c > 5.7% to ≥ 5.7%.",
        {"op": ">="},
        "select pid from observations where reading=5.7",
    )
    boundary(
        "Age at prescription",
        "Remove the age limit to include patients one day short of 18 at first prescription.",
        {"age": 0},
        "select pid from patients where birth-displacement=date '2006-03-02'",
    )

    guard = Guard(strict)

    def decision(groups):
        try:
            guard.release(groups)
        except HTTPException as exc:
            if exc.status_code != 403:
                raise
            return "Withheld"
        return "Released"

    record(
        "Privacy",
        "Minimum allowed cohort",
        "Run the study with exactly ten qualifying synthetic patients, all starting on their 18th birthday.",
        "Released",
        decision(steps) if len(steps[-1]) == 10 else "Unexpected cohort",
    )
    small = cohorts(db, f.model_copy(update={"value": 6.5}))
    record(
        "Privacy",
        "Small cohort",
        "Raise the threshold so the test cohort falls below the minimum.",
        "Withheld",
        decision(small) if 0 < len(small[-1]) < 10 else "Invalid test setup",
    )
    enlarged = (
        steps[-1] | {min(steps[0] - steps[-1])} if steps[0] - steps[-1] else steps[-1]
    )
    record(
        "Privacy",
        "Near-identical query",
        "Request a second aggregate that differs from the released cohort by one person.",
        "Withheld",
        decision([steps[0], enlarged]),
    )
    return results


def run_checks(strict=False):
    start = perf_counter()
    with TemporaryDirectory() as folder:
        baseline = fixture(Path(folder))
        db, _ = build(folder, token_bytes(32))
        with closing(db):
            results = check(db, baseline, strict)
    return dict(
        results=results,
        elapsed_ms=round((perf_counter() - start) * 1000),
        policy=Guard(strict).policy,
    )
