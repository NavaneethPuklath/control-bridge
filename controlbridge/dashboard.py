"""A single-file HTML dashboard with no scripts and no outside requests."""

from html import escape

LABEL = {"PASS": "Pass", "FAIL": "Fail", "STALE": "Out of date", "NOT_TESTED": "Not tested"}

STYLE = """
:root{--ink:#1c2430;--soft:#5b6675;--line:#d9dee5;--bg:#f5f6f8;--card:#fff;--good:#1f7a4d;--bad:#b3261e;--warn:#8a5a00;--idle:#5b6675;--mapped:#a9c3e6;--proven:#2459a6}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 system-ui,sans-serif}
main{max-width:1120px;margin:auto;padding:28px 20px 60px}h1{font-size:26px;margin:0}h2{font-size:18px;margin:34px 0 10px}
.sub,.note{color:var(--soft)}.note{font-size:13px;margin:6px 0 10px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin-top:20px}
.tile,.scroll{background:var(--card);border:1px solid var(--line);border-radius:6px}.tile{padding:14px 16px}
.tile b{display:block;font-size:28px;line-height:1.2}.tile span{color:var(--soft);font-size:13px}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:8px 12px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:13px;color:var(--soft);font-weight:600}tr:last-child td{border-bottom:0}td.n{white-space:nowrap}
.bar{position:relative;height:14px;background:#e6e9ee;min-width:220px;border-radius:2px;overflow:hidden}
.bar i{position:absolute;inset:0 auto 0 0;background:var(--mapped)}.bar i+i{background:var(--proven)}
.key{display:inline-block;width:11px;height:11px;margin:0 5px 0 12px;border-radius:2px}
.PASS{color:var(--good)}.FAIL,.high{color:var(--bad)}.STALE,.medium{color:var(--warn)}.NOT_TESTED,.low{color:var(--idle)}
.PASS,.FAIL,.STALE,.NOT_TESTED,.high,.medium,.low{font-weight:600;white-space:nowrap}
"""


def _table(head, rows):
    if not rows:
        return '<p class="note">Nothing to show.</p>'
    top = "".join(f"<th>{escape(h)}</th>" for h in head)
    body = "".join("<tr>" + "".join(r) + "</tr>" for r in rows)
    return f'<div class="scroll"><table><thead><tr>{top}</tr></thead><tbody>{body}</tbody></table></div>'


def _td(value, cls="", inner=""):
    text = escape(str(value))
    text = f'<span class="{inner}">{text}</span>' if inner else text
    return f'<td class="{cls}">{text}</td>' if cls else f"<td>{text}</td>"


def render(data):
    frameworks, cover = data["frameworks"], data["coverage"]
    controls, statuses = data["controls"], data["statuses"]
    passing = sum(s.result == "PASS" for s in statuses.values())
    high = sum(r["rating"] == "high" for r in data["risks"])
    late = sum(r["days"] < 0 for r in data["reminders"])
    reuse = data["reuse"]
    tiles = [
        (f"{passing} of {len(controls)}", "controls proven by a current test"),
        (high, "risks rated high after controls"),
        (sum(t["status"] == "open" for t in data["tasks"]), f"open tasks, {late} overdue"),
        (reuse["avoided"], f"evidence requests avoided ({reuse['separate']} down to {reuse['shared']})"),
    ]
    coverage_rows = []
    for key, c in cover.items():
        mapped, proven = 100 * c["mapped"] / c["total"], 100 * c["proven"] / c["total"]
        bar = f'<td><div class="bar"><i style="width:{mapped:.1f}%"></i><i style="width:{proven:.1f}%"></i></div></td>'
        coverage_rows.append([_td(frameworks[key].name, "n"), bar, _td(f"{c['mapped']} of {c['total']}", "n"),
                              _td(f"{c['proven']} of {c['total']}", "n")])
    order = {"FAIL": 0, "STALE": 1, "NOT_TESTED": 2, "PASS": 3}
    control_rows = [
        [_td(c.id, "n"), _td(c.title), _td(c.owner), _td(LABEL[s.result], "", s.result), _td(s.reason)]
        + [_td(", ".join(c.maps.get(k, [])) or "none") for k in frameworks]
        for c in controls.values() for s in [statuses[c.id]]
    ]
    ids = list(controls)
    control_rows = [r for _, r in sorted(zip(ids, control_rows), key=lambda p: (order[statuses[p[0]].result], p[0]))]
    risk_rows = [
        [_td(r["id"], "n"), _td(r["title"]), _td(r["owner"]), _td(r["inherent"]), _td(r["residual"]),
         _td(r["rating"].capitalize(), "", r["rating"]), _td(r["reason"])]
        for r in sorted(data["risks"], key=lambda r: (-r["residual"], r["id"]))
    ]
    task_rows = [
        [_td(t["id"], "n"), _td(t["control"], "n"), _td(t["owner"]), _td(t["due"], "n"), _td(t["when"], "n"), _td(t["why"])]
        for t in data["reminders"]
    ]
    suggestion_rows = [
        [_td(frameworks[s["framework"]].name, "n"), _td(s["requirement"], "n"), _td(s["summary"]),
         _td(f"{s['control']} {controls[s['control']].title}"), _td(f"{s['score']:.2f}")]
        for s in data["suggestions"][:15]
    ]
    tile_html = "".join(f'<div class="tile"><b>{escape(str(v))}</b><span>{escape(t)}</span></div>' for v, t in tiles)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Compliance dashboard</title><style>{STYLE}</style></head><body><main>
<h1>Compliance dashboard</h1><div class="sub">As of {data['as_of']}</div>
<div class="tiles">{tile_html}</div>
<h2>Framework coverage</h2>
<p class="note"><span class="key" style="background:var(--mapped);margin-left:0"></span>Mapped: a control addresses the requirement
<span class="key" style="background:var(--proven)"></span>Proven: every mapped control passes a current test</p>
{_table(["Framework", "Coverage", "Mapped", "Proven"], coverage_rows)}
<h2>Tasks that need attention</h2>{_table(["Task", "Control", "Owner", "Due", "When", "Why"], task_rows)}
<h2>Risk register</h2>
<p class="note">Score is likelihood times impact. High is 15 or more, medium is 8 or more.</p>
{_table(["Risk", "Title", "Owner", "Before controls", "After controls", "Rating", "Why"], risk_rows)}
<h2>Controls and mappings</h2>
{_table(["Control", "Title", "Owner", "Status", "Evidence"] + [f.name for f in frameworks.values()], control_rows)}
<h2>Suggested mappings to review</h2>
<p class="note">Ranked by text similarity. These are leads for a person to check, not decisions.</p>
{_table(["Framework", "Requirement", "Summary", "Closest control", "Similarity"], suggestion_rows)}
</main></body></html>
"""
