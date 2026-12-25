import argparse
import csv
import json
import sys
from datetime import date
from pathlib import Path

from . import catalog, crosswalk, dashboard, program, register


def build(folder, as_of):
    folder = Path(folder)
    frameworks = catalog.load()
    controls = program.load_controls(folder / "controls.json", frameworks)
    statuses = program.assess(controls, *program.load_assessments(folder / "assessments"), as_of)
    coverage = crosswalk.coverage(controls, statuses, frameworks)
    tasks_path = folder / "tasks.json"
    tasks = program.read_json(tasks_path) if tasks_path.exists() else []
    changed = register.update(program.read_json(folder / "risks.json"), tasks, controls, statuses, as_of)
    return {
        "as_of": as_of.isoformat(), "frameworks": frameworks, "controls": controls, "statuses": statuses,
        "coverage": coverage, "reuse": crosswalk.reuse(controls), "risks": changed.risks, "tasks": changed.tasks,
        "log": changed.log, "reminders": register.reminders(changed.tasks, as_of),
        "suggestions": crosswalk.suggest(controls, frameworks, {k: c["gaps"] for k, c in coverage.items()}),
        "overlaps": crosswalk.overlaps(controls, frameworks),
    }


def summary(data):
    lines = [f"Compliance summary, {data['as_of']}", "", f"{'Framework':<16}{'Mapped':>12}{'Proven':>12}"]
    for key, c in data["coverage"].items():
        mapped, proven = f"{c['mapped']}/{c['total']}", f"{c['proven']}/{c['total']}"
        lines.append(f"{data['frameworks'][key].name:<16}{mapped:>12}{proven:>12}")
    results = [s.result for s in data["statuses"].values()]
    lines += ["", "Controls: " + ", ".join(f"{results.count(r)} {r}" for r in ("PASS", "FAIL", "STALE", "NOT_TESTED"))]
    r = data["reuse"]
    lines.append(f"Evidence requests: {r['separate']} if each framework asks separately, {r['shared']} shared")
    lines.append(f"Register changes: {len(data['log'])}. Tasks needing attention: {len(data['reminders'])}")
    return "\n".join(lines)


def write_crosswalk(data, path):
    """One row per control, so the file opens in Excel, Power BI or Tableau."""
    with open(path, "w", newline="", encoding="utf-8") as handle:
        out = csv.writer(handle)
        out.writerow(["control", "title", "owner", "status", "evidence"] + list(data["frameworks"]))
        for c in data["controls"].values():
            out.writerow([c.id, c.title, c.owner, data["statuses"][c.id].result, c.evidence]
                         + ["; ".join(c.maps.get(k, [])) for k in data["frameworks"]])


def cmd_report(args):
    data = build(args.program, args.as_of)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "dashboard.html").write_text(dashboard.render(data), encoding="utf-8")
    write_crosswalk(data, out / "crosswalk.csv")
    for name in ("suggestions", "overlaps", "reminders"):
        (out / f"{name}.json").write_text(json.dumps(data[name], indent=2) + "\n", encoding="utf-8")
    print(summary(data))
    print(f"\nWrote {out}/")


def cmd_update(args):
    data = build(args.program, args.as_of)
    for e in data["log"]:
        print(f"{e['item']} {e['field']}: {e['from']} -> {e['to']} ({e['reason']})")
    if not data["log"]:
        print("No changes.")
    if not args.apply:
        print("\nDry run. Add --apply to save.")
        return
    folder = Path(args.program)
    for name in ("risks", "tasks"):
        (folder / f"{name}.json").write_text(json.dumps(data[name], indent=2) + "\n", encoding="utf-8")
    with open(folder / "changes.jsonl", "a", encoding="utf-8") as handle:
        for e in data["log"]:
            handle.write(json.dumps(e) + "\n")
    print("\nSaved.")


def cmd_evaluate(args):
    frameworks = catalog.load()
    controls = program.load_controls(Path(args.program) / "controls.json", frameworks)
    result = crosswalk.evaluate(controls, frameworks, args.k)
    print(f"Requirements where a hand-mapped control ranks in the top {args.k} of {len(controls)}\n")
    print(f"{'Framework':<16}{'Found':>10}{'Rate':>8}{'Random':>8}")
    for key, r in result.items():
        found = f"{r['hits']}/{r['total']}"
        print(f"{frameworks[key].name:<16}{found:>10}{r['rate']:>8.0%}{r['chance']:>8.0%}")
    hits, total = sum(r["hits"] for r in result.values()), sum(r["total"] for r in result.values())
    chance = sum(r["chance"] * r["total"] for r in result.values()) / total
    print(f"{'All':<16}{f'{hits}/{total}':>10}{hits / total:>8.0%}{chance:>8.0%}")


def cmd_csf(args):
    text = catalog.fetch_csf()
    path = catalog.CATALOG_DIR / "nistcsf.txt"
    same = path.exists() and path.read_text(encoding="utf-8") == text
    if args.check:
        print("NIST CSF catalog is current." if same else "NIST CSF catalog differs from NIST's copy.")
        return 0 if same else 2
    path.write_text(text, encoding="utf-8")
    print(f"Wrote {len(text.splitlines()) - 1} subcategories to {path.name}")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="controlbridge", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, func, text, dated=True):
        p = sub.add_parser(name, help=text)
        p.set_defaults(func=func)
        if name != "csf":
            p.add_argument("program", help="folder with controls.json, risks.json and assessments/")
        if dated:
            p.add_argument("--as-of", type=date.fromisoformat, default=date.today(), metavar="YYYY-MM-DD")
        return p

    add("report", cmd_report, "write the dashboard and crosswalk").add_argument("--out", default="out")
    add("update", cmd_update, "update risks and tasks from test results").add_argument("--apply", action="store_true")
    add("evaluate", cmd_evaluate, "measure the mapping suggestions", dated=False).add_argument("-k", type=int, default=3)
    add("csf", cmd_csf, "refresh the NIST CSF 2.0 list from NIST", dated=False).add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    try:
        return args.func(args) or 0
    except (ValueError, KeyError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
