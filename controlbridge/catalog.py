"""Framework requirement lists, and the NIST CSF 2.0 import from NIST's public OSCAL JSON."""

import json
import urllib.request
from dataclasses import dataclass
from pathlib import Path

CATALOG_DIR = Path(__file__).resolve().parent.parent / "catalog"
CSF_URL = ("https://raw.githubusercontent.com/usnistgov/oscal-content/main/"
           "nist.gov/CSF/v2.0/json/NIST_CSF_v2.0_catalog.json")


@dataclass
class Framework:
    key: str
    name: str
    edition: str
    requirements: dict  # id -> summary


def parse(key, text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines or not lines[0].startswith("# ") or " | " not in lines[0]:
        raise ValueError(f"{key}: first line must be '# name | edition'")
    name, edition = lines[0][2:].split(" | ", 1)
    requirements = {}
    for line in lines[1:]:
        rid, sep, summary = line.partition(" | ")
        if not sep or not summary:
            raise ValueError(f"{key}: bad line {line!r}")
        if rid in requirements:
            raise ValueError(f"{key}: {rid} is listed twice")
        requirements[rid] = summary
    return Framework(key, name, edition, requirements)


def load(directory=CATALOG_DIR):
    files = sorted(Path(directory).glob("*.txt"))
    if not files:
        raise ValueError(f"no framework files in {directory}")
    return {f.stem: parse(f.stem, f.read_text(encoding="utf-8")) for f in files}


def csf_from_oscal(document):
    """Return the catalog text for current CSF 2.0 subcategories. Withdrawn CSF 1.1 IDs are left out."""
    catalog = document["catalog"]
    rows = []

    def walk(node):
        for control in node.get("controls", []):
            withdrawn = any(p["name"] == "status" and p["value"] == "withdrawn" for p in control.get("props", []))
            if control.get("class") == "subcategory" and not withdrawn:
                prose = next(p["prose"] for p in control["parts"] if p["name"] == "statement")
                rows.append((control["id"], " ".join(prose.split())))
            walk(control)

    for group in catalog["groups"]:
        walk(group)
    if not rows:
        raise ValueError("no subcategories found: the OSCAL layout may have changed")
    head = f"# NIST CSF | 2.0, from NIST OSCAL catalog version {catalog['metadata']['version']}"
    return "\n".join([head] + [f"{rid} | {prose}" for rid, prose in rows]) + "\n"


def fetch_csf(url=CSF_URL):
    with urllib.request.urlopen(url, timeout=60) as response:
        return csf_from_oscal(json.load(response))
