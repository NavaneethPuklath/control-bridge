"""Loads a compliance program folder and works out the status of every control."""

import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

SEVERITY = {"critical": 3, "high": 2, "medium": 1, "low": 0}


@dataclass
class Control:
    id: str
    title: str
    description: str
    owner: str
    evidence: str
    severity: str
    frequency_days: int
    maps: dict
    tests: list = field(default_factory=list)  # automated test IDs that prove this control


@dataclass
class Status:
    result: str  # PASS, FAIL, STALE or NOT_TESTED
    reason: str
    severity: str
    tested_on: str = ""


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"{Path(path).name}: not valid JSON ({error})") from None


def load_controls(path, frameworks):
    controls = {}
    for row in read_json(path):
        try:
            control = Control(**row)
        except TypeError as error:
            raise ValueError(f"controls.json: {row.get('id', '?')}: {error}") from None
        if control.id in controls:
            raise ValueError(f"controls.json: {control.id} is listed twice")
        if control.severity not in SEVERITY:
            raise ValueError(f"controls.json: {control.id}: unknown severity {control.severity!r}")
        for key, ids in control.maps.items():
            if key not in frameworks:
                raise ValueError(f"controls.json: {control.id}: unknown framework {key!r}")
            for rid in ids:
                if rid not in frameworks[key].requirements:
                    raise ValueError(f"controls.json: {control.id}: {key} has no requirement {rid!r}")
        controls[control.id] = control
    return controls


def load_assessments(folder):
    """Return {test or control ID: (result, reason, severity or None, date)}.

    automated/<YYYY-MM-DD>.json is EvidenceGuard results.json. The newest file wins.
    manual.json holds results a person recorded, keyed by control ID.
    """
    automated, manual = {}, {}
    files = sorted((Path(folder) / "automated").glob("*.json"))
    if files:
        day = date.fromisoformat(files[-1].stem).isoformat()
        for row in read_json(files[-1]):
            count = len(row["exceptions"])
            reason = f"{row['id']}: {count} exceptions in {row['tested']} tested"
            automated[row["id"]] = (row["status"], reason, row["severity"], day)
    path = Path(folder) / "manual.json"
    if path.exists():
        for row in read_json(path):
            if row["result"] not in ("PASS", "FAIL"):
                raise ValueError(f"manual.json: {row['control']}: result must be PASS or FAIL")
            day = date.fromisoformat(row["date"]).isoformat()
            if row["control"] not in manual or manual[row["control"]][3] < day:
                manual[row["control"]] = (row["result"], row["note"], None, day)
    return automated, manual


def assess(controls, automated, manual, as_of):
    """Fail wins over everything, and a missing or old result never counts as a pass."""
    known = {t for c in controls.values() for t in c.tests}
    for test in automated:
        if test not in known:
            raise ValueError(f"automated test {test} is not linked to any control")
    for cid in manual:
        if cid not in controls:
            raise ValueError(f"manual.json: unknown control {cid}")
    statuses = {}
    for control in controls.values():
        found = [automated.get(t, ("NO_DATA", f"{t}: no result", None, "")) for t in control.tests]
        if control.id in manual:
            found.append(manual[control.id])
        if any(day > as_of.isoformat() for *_, day in found):
            raise ValueError(f"{control.id}: result is dated after {as_of}")
        fails = [f for f in found if f[0] == "FAIL"]
        missing = [f for f in found if f[0] not in ("PASS", "FAIL")]
        oldest = min((f[3] for f in found if f[3]), default="")
        limit = (as_of - timedelta(days=control.frequency_days)).isoformat()
        if fails:
            worst = max((f[2] or control.severity for f in fails), key=SEVERITY.get)
            statuses[control.id] = Status("FAIL", "; ".join(f[1] for f in fails), worst, oldest)
        elif not found or missing:
            reason = "; ".join(f[1] for f in missing) or "no test result recorded"
            statuses[control.id] = Status("NOT_TESTED", reason, control.severity, oldest)
        elif oldest < limit:
            statuses[control.id] = Status(
                "STALE", f"last tested {oldest}, due every {control.frequency_days} days", control.severity, oldest)
        else:
            statuses[control.id] = Status("PASS", "; ".join(f[1] for f in found), control.severity, oldest)
    return statuses
