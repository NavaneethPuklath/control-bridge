import contextlib
import io
import json
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path

from controlbridge import catalog, cli, crosswalk, program, register
from controlbridge.program import Control, Status

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "sample_program"
DAY = date(2026, 12, 23)


def control(cid="C-1", tests=(), severity="medium", frequency=90, **maps):
    return Control(cid, f"Title {cid}", "Text.", "Owner", "Export", severity, frequency, maps, list(tests))


def run(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main([str(a) for a in args])
    return code, out.getvalue(), err.getvalue()


class CatalogTests(unittest.TestCase):
    def test_published_counts(self):
        sizes = {k: len(f.requirements) for k, f in catalog.load().items()}
        self.assertEqual(sizes, {"iso27001": 93, "iso27701": 49, "iso42001": 38, "nistcsf": 106, "pcidss": 50, "soc2": 38})

    def test_duplicate_and_malformed_lines_are_refused(self):
        for text in ("# A | 1\nX | a\nX | b", "# A | 1\nX", "X | a"):
            with self.assertRaises(ValueError):
                catalog.parse("a", text)

    def test_csf_import_drops_withdrawn_ids(self):
        def sub(cid, props=()):
            return {"id": cid, "class": "subcategory", "props": list(props),
                    "parts": [{"name": "statement", "prose": f"text  {cid}"}]}
        old = sub("PR.AC-01", [{"name": "status", "value": "withdrawn"}])
        doc = {"catalog": {"metadata": {"version": "9"}, "groups": [
            {"controls": [{"id": "PR.AA", "class": "category", "controls": [sub("PR.AA-01"), old]}]}]}}
        self.assertEqual(catalog.csf_from_oscal(doc).splitlines()[1:], ["PR.AA-01 | text PR.AA-01"])


class ControlFileTests(unittest.TestCase):
    def load(self, **change):
        row = {**control(soc2=["CC6.1"]).__dict__, **change}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "controls.json"
            path.write_text(json.dumps([row]))
            return program.load_controls(path, catalog.load())

    def test_valid(self):
        self.assertIn("C-1", self.load())

    def test_unknown_requirement_framework_severity_and_field(self):
        for change in ({"maps": {"soc2": ["CC99"]}}, {"maps": {"hipaa": ["1"]}}, {"severity": "huge"}, {"extra": 1}):
            with self.assertRaises(ValueError):
                self.load(**change)


class AssessTests(unittest.TestCase):
    def status(self, c, automated=None, manual=None):
        return program.assess({c.id: c}, automated or {}, manual or {}, DAY)[c.id]

    def test_pass(self):
        self.assertEqual(self.status(control(), manual={"C-1": ("PASS", "ok", None, "2026-12-01")}).result, "PASS")

    def test_fail_beats_a_pass_and_takes_the_test_severity(self):
        automated = {"A": ("PASS", "a", "low", "2026-12-23"), "B": ("FAIL", "b", "critical", "2026-12-23")}
        got = self.status(control(tests=["A", "B"]), automated)
        self.assertEqual((got.result, got.severity), ("FAIL", "critical"))

    def test_missing_or_empty_results_never_pass(self):
        self.assertEqual(self.status(control()).result, "NOT_TESTED")
        self.assertEqual(self.status(control(tests=["A"])).result, "NOT_TESTED")
        self.assertEqual(self.status(control(tests=["A"]), {"A": ("NO_DATA", "a", "low", "2026-12-23")}).result, "NOT_TESTED")

    def test_old_result_is_stale_the_day_after_the_limit(self):
        at_limit = {"C-1": ("PASS", "ok", None, "2026-09-24")}
        past = {"C-1": ("PASS", "ok", None, "2026-09-23")}
        self.assertEqual(self.status(control(), manual=at_limit).result, "PASS")
        self.assertEqual(self.status(control(), manual=past).result, "STALE")

    def test_future_dates_and_unlinked_tests_are_refused(self):
        with self.assertRaises(ValueError):
            self.status(control(), manual={"C-1": ("PASS", "ok", None, "2027-01-01")})
        with self.assertRaises(ValueError):
            self.status(control(), {"ZZ": ("PASS", "z", "low", "2026-12-23")})


class CrosswalkTests(unittest.TestCase):
    def test_shared_requirement_is_proven_only_if_all_its_controls_pass(self):
        frameworks = {"f": catalog.Framework("f", "F", "1", {"1": "a", "2": "b", "3": "c"})}
        controls = {"C-1": control("C-1", f=["1", "2"]), "C-2": control("C-2", f=["2"])}
        statuses = {"C-1": Status("PASS", "", "low"), "C-2": Status("FAIL", "", "low")}
        got = crosswalk.coverage(controls, statuses, frameworks)["f"]
        self.assertEqual((got["mapped"], got["proven"], got["gaps"]), (2, 1, ["3"]))

    def test_reuse_counts_frameworks_not_requirements(self):
        got = crosswalk.reuse({"C-1": control(a=["1", "2"], b=["1"]), "C-2": control(a=["3"], b=[])})
        self.assertEqual(got, {"separate": 3, "shared": 2, "avoided": 1})

    def test_suggestions_cover_gaps_only(self):
        data = cli.build(SAMPLE, DAY)
        for s in data["suggestions"]:
            self.assertIn(s["requirement"], data["coverage"][s["framework"]]["gaps"])

    def test_suggestions_beat_chance_in_every_framework(self):
        frameworks = catalog.load()
        controls = program.load_controls(SAMPLE / "controls.json", frameworks)
        for result in crosswalk.evaluate(controls, frameworks).values():
            self.assertGreater(result["rate"], 3 * result["chance"])


class RegisterTests(unittest.TestCase):
    def score(self, *results):
        statuses = {f"C-{i}": Status(r, "", "low") for i, r in enumerate(results)}
        return register.residual({"likelihood": 4, "impact": 5, "controls": list(statuses)}, statuses)[0]

    def test_residual_rule(self):
        self.assertEqual(self.score("PASS", "PASS"), 10)
        self.assertEqual(self.score("PASS", "FAIL"), 15)
        self.assertEqual(self.score("PASS", "FAIL", "STALE"), 20)
        self.assertEqual(self.score(), 20)

    def tasks(self, result, severity="medium", tasks=(), day=DAY):
        return register.update_tasks(tasks, {"C-1": control()}, {"C-1": Status(result, "why", severity)}, day)

    def test_task_opens_once_keeps_its_due_date_and_closes(self):
        first, log = self.tasks("FAIL")
        self.assertEqual((len(first), first[0]["due"], len(log)), (1, "2027-02-21", 1))
        again, log = self.tasks("FAIL", tasks=first, day=date(2027, 1, 5))
        self.assertEqual((len(again), again[0]["due"], log), (1, "2027-02-21", []))
        done, log = self.tasks("PASS", tasks=again, day=date(2027, 1, 9))
        self.assertEqual((done[0]["status"], done[0]["closed"], len(log)), ("closed", "2027-01-09", 1))
        reopened, _ = self.tasks("FAIL", tasks=done, day=date(2027, 2, 1))
        self.assertEqual([t["id"] for t in reopened], ["T-001", "T-002"])

    def test_higher_severity_brings_the_due_date_forward(self):
        first, _ = self.tasks("STALE")
        second, log = self.tasks("FAIL", "critical", first)
        self.assertEqual((second[0]["due"], log[0]["field"]), ("2026-12-30", "due"))

    def test_reminders(self):
        def task(i, due, status="open"):
            return {"id": i, "due": due, "status": status}
        got = register.reminders([task("A", "2026-12-30"), task("B", "2026-12-20"), task("C", "2026-12-31"),
                                  task("D", "2026-12-01", "closed"), task("E", "2026-12-23")], DAY)
        self.assertEqual([(t["id"], t["when"]) for t in got],
                         [("B", "3 days overdue"), ("E", "due today"), ("A", "due in 7 days")])


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        self.program = self.folder / "p"
        shutil.copytree(SAMPLE, self.program)

    def test_update_is_a_dry_run_until_applied_and_then_settles(self):
        before = (self.program / "risks.json").read_text()
        run("update", self.program, "--as-of", DAY)
        self.assertEqual((self.program / "risks.json").read_text(), before)
        self.assertEqual(run("update", self.program, "--as-of", DAY, "--apply")[0], 0)
        self.assertNotEqual((self.program / "risks.json").read_text(), before)
        self.assertIn("No changes.", run("update", self.program, "--as-of", DAY)[1])

    def test_report_matches_the_committed_sample(self):
        code, _, err = run("report", self.program, "--as-of", DAY, "--out", self.folder / "out")
        self.assertEqual((code, err), (0, ""))
        for path in (ROOT / "sample_report").iterdir():
            self.assertEqual((self.folder / "out" / path.name).read_text(), path.read_text(), path.name)

    def test_dashboard_escapes_text_from_files(self):
        path = self.program / "risks.json"
        risks = json.loads(path.read_text())
        risks[0]["title"] = "<script>alert(1)</script>"
        path.write_text(json.dumps(risks))
        run("report", self.program, "--as-of", DAY, "--out", self.folder / "out")
        self.assertNotIn("<script", (self.folder / "out" / "dashboard.html").read_text())

    def test_bad_input_gives_a_message_not_a_traceback(self):
        (self.program / "controls.json").write_text("{")
        code, _, err = run("report", self.program, "--as-of", DAY)
        self.assertEqual(code, 1)
        self.assertIn("controls.json", err)


if __name__ == "__main__":
    unittest.main()
