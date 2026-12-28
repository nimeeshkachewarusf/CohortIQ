"""Cohort evaluation and session-wide disclosure controls."""

from datetime import datetime, timezone
from threading import Lock
from typing import Literal
import hashlib, json, re
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    diagnosis: str = ""
    drug: str = ""
    age: int = Field(default=0, ge=0, le=120)
    lab: str = ""
    op: Literal[">", "<", ">=", "<="] = ">"
    value: FiniteFloat = 5.7
    after: bool = False
    before: bool = False
    window: int = Field(default=0, ge=0, le=36500)
    unit: Literal["days", "months"] = "days"
    readings: int = Field(default=1, ge=1, le=1000)


def cohorts(db, f):
    timed = f.after or f.before
    if (
        (f.age and not f.drug)
        or (timed and not (f.lab and f.drug))
        or (f.after and f.before)
        or (f.window and not timed)
        or (f.readings > 1 and not f.lab)
    ):
        raise HTTPException(400, "Check medication, lab and timing criteria.")
    steps = []

    def narrow(sql, args):
        ids = {r[0] for r in db.execute(sql, args).fetchall()}
        steps.append(ids if not steps else steps[-1] & ids)

    narrow("select pid from patients", [])
    if f.diagnosis:
        narrow("select pid from conditions where code=?", [f.diagnosis])
    anchor = "(select pid,min(dt) as first_rx from rx where drug=? group by pid)"
    if f.drug:
        narrow("select pid from " + anchor, [f.drug])
    if f.age:
        narrow(
            f"""select pid from {anchor} join patients using(pid)
        where first_rx-displacement >= (birth-displacement)+?*interval '1 year'""",
            [f.drug, f.age],
        )
    if f.lab:
        source = "observations"
        args = []
        if timed:
            source += f" join {anchor} using(pid) join patients using(pid)"
            args.append(f.drug)
        condition = f"code=? and reading {f.op} ?"
        args.extend([f.lab, f.value])
        if timed:
            condition += " and dt>first_rx" if f.after else " and dt<first_rx"
            if f.window:
                bound = "<=" if f.after else ">="
                condition += f" and dt-displacement {bound} (first_rx-displacement)+?*interval '1 {f.unit}'"
                args.append(f.window if f.after else -f.window)
        narrow(
            f"select pid from {source} where {condition} group by pid having count(distinct dt)>=?",
            args + [f.readings],
        )
    return steps


class Guard:
    """Every nonempty intersection of released sets and complements must have >=10 members."""

    def __init__(self):
        self.cells = []
        self.lock = Lock()
        self.released = self.blocked = 0

    def release(self, steps):
        with self.lock:
            cells = self.cells or [steps[0]]
            for group in steps:
                cells = [
                    part
                    for cell in cells
                    for part in (cell & group, cell - group)
                    if part
                ]
                if len(group) < 10 or any(len(c) < 10 for c in cells):
                    self.blocked += 1
                    raise HTTPException(
                        403, "Withheld by cohort or overlap safeguards."
                    )
            self.cells = cells
            self.released += 1
            return list(map(len, steps))


def receipt(f, counts, fingerprint):
    body = dict(
        version="2.0",
        dataset=fingerprint,
        filters=f.model_dump(),
        counts=counts,
        minimum=10,
        anchor="first prescription",
        frequency="distinct calendar days",
        policy="session partition v1",
        dates="patient-shifted",
    )
    body["id"] = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    body["created"] = datetime.now(timezone.utc).isoformat()
    return body


def interpret(question, catalog):
    """Parse a limited English grammar, rejecting unmatched words."""
    s = " ".join(question.lower().strip(" ?.!").split())
    s = re.sub(r"^how many ", "", s)
    s = re.sub(r"^(patients|people) who ", r"\1 ", s)
    # An omitted population means all patients, without an age restriction.
    if s.startswith(("with ", "had ", "have ")):
        s = "patients " + s
    for i, word in enumerate(
        "one two three four five six seven eight nine ten eleven twelve".split(), 1
    ):
        s = s.replace("within " + word + " ", "within " + str(i) + " ")
    s = s.replace(" of starting ", " after starting ")
    m = re.fullmatch(
        r"(adults|patients|people)(?: with (.+?))? (?:had|have) (?:an? )?(.+?) (above|below|at least|at most|>=|<=|>|<) (-?\d+(?:\.\d+)?)(%)?(?: within (\d+) (days?|months?))?(?: (after|before) (?:starting |first )?(.+))?",
        s,
    )
    if not m:
        raise HTTPException(400, "Try “How many patients with diabetes had HbA1c above 5.7%?”")
    who, dx, lab, op, value, pct, n, unit, relation, drug = m.groups()

    def match(kind, name):
        if not name:
            return ""
        alias = {
            "hba1c": "4548-4",
            "a1c": "4548-4",
            "type 2 diabetes": "44054006",
            "diabetes": "44054006",
        }
        term = alias.get(name, name)
        found = {
            v
            for k, v, label, code in catalog
            if k == kind and term in (code, v, label.split(" · ")[0].lower())
        }
        if len(found) != 1:
            raise HTTPException(
                400, "Unknown or ambiguous term. Use a catalog code or exact name."
            )
        return found.pop()

    code = match("lab", lab)
    if (
        (
            pct
            and not any(
                k == "lab" and v == code and label.endswith(" · %")
                for k, v, label, _ in catalog
            )
        )
        or (who == "adults" and not drug)
        or (n and (not relation or not 1 <= int(n) <= 36500))
    ):
        raise HTTPException(400, "Check the lab unit, medication anchor and window.")
    return Filters(
        diagnosis=match("diagnosis", dx),
        drug=match("drug", drug),
        lab=code,
        age=18 if who == "adults" else 0,
        value=float(value),
        op={"above": ">", "below": "<", "at least": ">=", "at most": "<="}.get(op, op),
        after=relation == "after",
        before=relation == "before",
        window=int(n or 0),
        unit="months" if unit and unit.startswith("month") else "days",
    )
