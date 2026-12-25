# ControlBridge

[![tests](https://github.com/NavaneethPuklath/control-bridge/actions/workflows/tests.yml/badge.svg)](https://github.com/NavaneethPuklath/control-bridge/actions/workflows/tests.yml)

ControlBridge maps one set of security controls to SOC 2, ISO/IEC 27001, 27701 and 42001, PCI DSS and NIST CSF 2.0. It reads test results, updates the risk register, assigns follow-up tasks and writes a compliance dashboard.

Python 3.10+, **no third-party dependencies**.

> **The sample program is synthetic.** The company, risks and results are made up. The mappings are my own reading of the frameworks and have not been reviewed by an auditor.

![Compliance dashboard](docs/dashboard.png)

## Quick start

```bash
git clone https://github.com/NavaneethPuklath/control-bridge.git
cd control-bridge

# Dashboard, crosswalk CSV, suggestions and reminders
python3 -m controlbridge report sample_program --as-of 2026-12-23 --out out

# Show what would change in the risk register and task list, then save it
python3 -m controlbridge update sample_program --as-of 2026-12-23
python3 -m controlbridge update sample_program --as-of 2026-12-23 --apply
```

`crosswalk.csv` has one row per control, so it opens in Excel, Power BI or Tableau.

## What the sample shows

30 controls map to 231 of 374 listed requirements. If each framework asked for evidence separately, that would be 111 requests. Sharing evidence brings it down to 30.

| Framework | Requirements listed | Mapped | Proven |
|---|---|---|---|
| ISO/IEC 27001:2022, Annex A | 93 | 62 | 42 |
| ISO/IEC 27701:2019, clauses 7 and 8 | 49 | 20 | 16 |
| ISO/IEC 42001:2023, Annex A | 38 | 19 | 7 |
| NIST CSF 2.0 | 106 | 51 | 38 |
| PCI DSS 4.0.1, **selected** requirements | 50 | 49 | 34 |
| SOC 2, Security, Availability and Confidentiality | 38 | 30 | 19 |

**Mapped** means a control claims the requirement. **Proven** means every control mapped to it passes a current test. A mapping without a passing test is not evidence, so the two are kept apart.

## How the automation decides

**Control status**
1. Any failed test makes the control `FAIL`.
2. A missing result makes it `NOT_TESTED`.
3. A result older than the control's test frequency makes it `STALE`.
4. Only then is it `PASS`.

**Risk score** is likelihood times impact, each 1 to 5. Likelihood drops by 2 if every linked control passes, by 1 if at least half do, and otherwise stays the same. High is 15 or more, medium is 8 or more.

**Tasks**
- Each control that is not proven gets one open task for its owner.
- It is due in 7, 30, 60 or 90 days for critical, high, medium or low severity.
- Running again never creates a second task or pushes the date back. Higher severity brings the date forward.
- The task closes when the control passes.
- `reminders.json` lists tasks that are overdue or due within 7 days. Sending them is left to your mail or ticket system.

Every change is added to `changes.jsonl` with the old value, the new value and the reason. `update` is a dry run unless you add `--apply`.

## Suggested mappings

For each requirement with no control, ControlBridge ranks the closest controls by text similarity (TF-IDF and cosine similarity). It also lists pairs of similar controls that may be duplicate tests. A person decides what to accept. Nothing is mapped automatically.

`python3 -m controlbridge evaluate sample_program` checks the ranking against my hand-made mappings:

| Framework | Correct control in top 3 of 30 | Random guess |
|---|---|---|
| ISO/IEC 27001 | 52 of 62 (84%) | 11% |
| ISO/IEC 27701 | 16 of 20 (80%) | 10% |
| ISO/IEC 42001 | 17 of 19 (89%) | 11% |
| NIST CSF 2.0 | 33 of 51 (65%) | 11% |
| PCI DSS | 41 of 49 (84%) | 10% |
| SOC 2 | 25 of 30 (83%) | 13% |
| All | 184 of 231 (80%) | 11% |

NIST CSF is the fairest row, because NIST wrote that text. I wrote the summaries for the other frameworks and the controls, so shared wording makes those rows look better than they would on the official text.

## Input files

| File | Content |
|---|---|
| `controls.json` | Controls with owner, evidence, test frequency and mappings. An ID that is not in the catalog stops the run. |
| `risks.json` | Risks with likelihood, impact, owner and linked controls |
| `assessments/automated/YYYY-MM-DD.json` | `results.json` from [EvidenceGuard](https://github.com/NavaneethPuklath/evidence-guard), which tests Okta, Google Workspace, GCP and endpoint exports. The newest file is used. |
| `assessments/manual.json` | Results a person recorded |

Files are plain JSON and CSV. There is no built-in connection to a GRC platform.

## Framework text

ISO, PCI DSS and SOC 2 text is copyrighted, so `catalog/` holds requirement numbers with short summaries in my own words. Use the official documents for real work. NIST CSF 2.0 is imported from [NIST's OSCAL JSON](https://github.com/usnistgov/oscal-content):

```bash
python3 -m controlbridge csf          # refresh
python3 -m controlbridge csf --check  # exit code 2 if NIST's copy has changed
```

## Tests

```bash
python3 -m unittest discover -s tests -v
```

22 tests cover the catalog, control status, coverage, the risk and task rules, and the commands. GitHub Actions runs them on Python 3.10, 3.12 and 3.13, then runs EvidenceGuard and feeds its output into ControlBridge.

Built with [Claude Code](https://claude.com/claude-code).

## License

MIT
