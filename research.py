"""Cohort evaluation and session-wide disclosure controls."""

from datetime import datetime, timezone
from threading import Lock
from typing import Literal
import hashlib, json
from questions import parse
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
        (f.age and not (f.drug or f.lab))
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
    if f.age and f.drug:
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
        if f.age and not f.drug:
            # Apply age before grouping so childhood readings never satisfy frequency.
            source += " join patients using(pid)"
            condition += (
                " and dt-displacement >= (birth-displacement)+?*interval '1 year'"
            )
            args.append(f.age)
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
    """Session disclosure checks for a fixed patient universe."""

    def __init__(self, strict=False):
        self.strict = strict
        self.policy = "full partition" if strict else "pairwise difference"
        self.history = []
        self.lock = Lock()
        self.released = self.blocked = 0

    def extend(self, history, group, population):
        if len(group) < 10 or 0 < len(population) - len(group) < 10:
            return None
        if self.strict:
            cells = [
                part
                for cell in history
                for part in (cell & group, cell - group)
                if part
            ]
            return None if any(len(c) < 10 for c in cells) else cells

        # Block near-identical and near-complementary sets. A small intersection
        # alone is not exposed by publishing two independent totals.
        for prior in history:
            distance = len(prior ^ group)
            if 0 < distance < 10 or 0 < len(population) - distance < 10:
                return None
        if group == population or group in history:
            return history
        return [*history, frozenset(group)]

    def release(self, steps):
        with self.lock:
            history = self.history or ([steps[0]] if self.strict else [])
            # Prioritize the answer. Optional breakdowns may be more revealing.
            counts = [None] * len(steps)
            final = len(steps) - 1
            for index in [final, *range(final)]:
                group = steps[index]
                candidate = self.extend(history, group, steps[0])
                if candidate is None:
                    if index != final:
                        continue
                    self.blocked += 1
                    raise HTTPException(
                        403, "Withheld by cohort or overlap safeguards."
                    )
                history = candidate
                counts[index] = len(group)
            self.history = history
            self.released += 1
            return counts


def receipt(f, counts, fingerprint, policy="pairwise difference"):
    body = dict(
        version="2.0",
        dataset=fingerprint,
        filters=f.model_dump(),
        counts=counts,
        minimum=10,
        anchor="first prescription"
        if f.drug
        else ("qualifying lab date" if f.age else None),
        frequency="distinct calendar days",
        policy=policy,
        dates="patient-shifted",
    )
    body["id"] = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    body["created"] = datetime.now(timezone.utc).isoformat()
    return body


def interpret(question, catalog, previous=None, search=None):
    return parse(question, catalog, Filters, previous, search)
