"""Risk register updates, task assignment and reminders. Every change is logged with its reason."""

from dataclasses import dataclass
from datetime import date, timedelta

DUE_DAYS = {"critical": 7, "high": 30, "medium": 60, "low": 90}
REMIND_DAYS = 7


def rating(score):
    return "high" if score >= 15 else "medium" if score >= 8 else "low"


@dataclass
class Update:
    risks: list
    tasks: list
    log: list


def residual(risk, statuses):
    """Likelihood drops by 2 if every linked control passes, by 1 if at least half do, else not at all."""
    passing = [c for c in risk["controls"] if statuses[c].result == "PASS"]
    total = len(risk["controls"])
    drop = 2 if total and len(passing) == total else 1 if total and 2 * len(passing) >= total else 0
    likelihood = max(1, risk["likelihood"] - drop)
    failing = [c for c in risk["controls"] if c not in passing]
    reason = f"{len(passing)} of {total} linked controls pass"
    return likelihood * risk["impact"], reason + (f"; not proven: {', '.join(failing)}" if failing else "")


def update_risks(risks, statuses, as_of):
    out, log = [], []
    for risk in risks:
        for field in ("likelihood", "impact"):
            if risk[field] not in (1, 2, 3, 4, 5):
                raise ValueError(f"risks.json: {risk['id']}: {field} must be 1 to 5")
        for cid in risk["controls"]:
            if cid not in statuses:
                raise ValueError(f"risks.json: {risk['id']}: unknown control {cid}")
        score, reason = residual(risk, statuses)
        new = {**risk, "inherent": risk["likelihood"] * risk["impact"], "residual": score,
               "rating": rating(score), "reason": reason}
        if risk.get("residual") != score:
            log.append({"date": as_of.isoformat(), "item": risk["id"], "field": "residual",
                        "from": risk.get("residual"), "to": score, "reason": reason})
        out.append(new)
    return out, log


def update_tasks(tasks, controls, statuses, as_of):
    """One open task per control that is not proven. Reruns keep the first due date unless severity rises."""
    out, log = [dict(t) for t in tasks], []
    open_tasks = {t["control"]: t for t in out if t["status"] == "open"}
    today = as_of.isoformat()

    def record(task, field, old, new, reason):
        log.append({"date": today, "item": task["id"], "field": field, "from": old, "to": new, "reason": reason})

    number = max((int(t["id"].split("-")[1]) for t in out), default=0)
    for cid, status in statuses.items():
        task = open_tasks.get(cid)
        if status.result == "PASS":
            if task:
                task.update(status="closed", closed=today)
                record(task, "status", "open", "closed", f"{cid} passes")
            continue
        due = (as_of + timedelta(days=DUE_DAYS[status.severity])).isoformat()
        if task is None:
            number += 1
            task = {"id": f"T-{number:03d}", "control": cid, "owner": controls[cid].owner, "opened": today,
                    "due": due, "status": "open", "why": f"{status.result}: {status.reason}"}
            out.append(task)
            record(task, "status", None, "open", task["why"])
            continue
        task["why"] = f"{status.result}: {status.reason}"
        if due < task["due"]:
            record(task, "due", task["due"], due, f"severity is now {status.severity}")
            task["due"] = due
    for cid, task in open_tasks.items():
        if cid not in statuses:
            raise ValueError(f"tasks.json: {task['id']}: unknown control {cid}")
    return out, log


def reminders(tasks, as_of):
    out = []
    for task in tasks:
        if task["status"] != "open":
            continue
        days = (date.fromisoformat(task["due"]) - as_of).days
        if days <= REMIND_DAYS:
            when = f"{-days} days overdue" if days < 0 else "due today" if days == 0 else f"due in {days} days"
            out.append({**task, "days": days, "when": when})
    return sorted(out, key=lambda t: (t["days"], t["id"]))


def update(risks, tasks, controls, statuses, as_of):
    new_risks, risk_log = update_risks(risks, statuses, as_of)
    new_tasks, task_log = update_tasks(tasks, controls, statuses, as_of)
    return Update(new_risks, new_tasks, risk_log + task_log)
