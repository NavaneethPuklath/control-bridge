"""Cross-framework analysis: coverage, shared evidence, gaps, and text-based mapping suggestions."""

import math
import re
from collections import Counter
from itertools import combinations

STOP = set("a an and are as at be been by for from how in into is it its of on or other that the their "
           "them they this to up when which who with so not no every each only all any more than".split())


def coverage(controls, statuses, frameworks):
    """Mapped means a control claims the requirement. Proven means every control mapped to it passes."""
    out = {}
    for key, framework in frameworks.items():
        linked = {rid: [] for rid in framework.requirements}
        for control in controls.values():
            for rid in control.maps.get(key, []):
                linked[rid].append(control.id)
        mapped = [r for r, c in linked.items() if c]
        proven = [r for r in mapped if all(statuses[c].result == "PASS" for c in linked[r])]
        out[key] = {
            "total": len(linked), "mapped": len(mapped), "proven": len(proven),
            "gaps": [r for r, c in linked.items() if not c], "linked": linked,
        }
    return out


def reuse(controls):
    """Evidence requests if each framework asks on its own, against one request per control."""
    separate = sum(len([k for k, ids in c.maps.items() if ids]) for c in controls.values())
    return {"separate": separate, "shared": len(controls), "avoided": separate - len(controls)}


def tokens(text):
    out = []
    for word in re.findall(r"[a-z]+", text.lower()):
        if word in STOP or len(word) < 2:
            continue
        for end in ("ations", "ation", "ments", "ment", "ings", "ing", "ied", "ies", "ed", "es", "s"):
            if word.endswith(end) and len(word) - len(end) >= 4:
                word = word[: -len(end)]
                break
        out.append(word.rstrip("e") if len(word) > 4 else word)
    return out


class Matcher:
    """TF-IDF vectors with cosine similarity, fitted on requirement and control text."""

    def __init__(self, texts):
        docs = [set(tokens(t)) for t in texts]
        counts = Counter(w for d in docs for w in d)
        self.idf = {w: math.log((1 + len(docs)) / (1 + n)) + 1 for w, n in counts.items()}

    def vector(self, text):
        raw = {w: (1 + math.log(n)) * self.idf.get(w, 0) for w, n in Counter(tokens(text)).items()}
        size = math.sqrt(sum(v * v for v in raw.values())) or 1
        return {w: v / size for w, v in raw.items()}

    @staticmethod
    def score(a, b):
        return sum(v * b.get(w, 0) for w, v in a.items())


def control_text(control):
    return f"{control.title}. {control.description}"


def _fit(controls, frameworks):
    requirement_texts = [s for f in frameworks.values() for s in f.requirements.values()]
    matcher = Matcher(requirement_texts + [control_text(c) for c in controls.values()])
    vectors = {c.id: matcher.vector(control_text(c)) for c in controls.values()}
    return matcher, vectors


def suggest(controls, frameworks, gaps, minimum=0.2, top=3):
    """For each unmapped requirement, the controls whose text is closest. A person decides."""
    matcher, vectors = _fit(controls, frameworks)
    out = []
    for key, rids in gaps.items():
        for rid in rids:
            target = matcher.vector(frameworks[key].requirements[rid])
            ranked = sorted(((matcher.score(v, target), cid) for cid, v in vectors.items()), key=lambda p: (-p[0], p[1]))
            for score, cid in ranked[:top]:
                if score >= minimum:
                    out.append({"framework": key, "requirement": rid, "summary": frameworks[key].requirements[rid],
                                "control": cid, "score": round(score, 2)})
    return sorted(out, key=lambda s: -s["score"])


def overlaps(controls, frameworks, minimum=0.35):
    """Pairs of controls with similar text: possible duplicate tests."""
    _, vectors = _fit(controls, frameworks)
    pairs = []
    for a, b in combinations(vectors, 2):
        score = Matcher.score(vectors[a], vectors[b])
        if score >= minimum:
            pairs.append({"a": a, "b": b, "score": round(score, 2)})
    return sorted(pairs, key=lambda p: -p["score"])


def evaluate(controls, frameworks, k=3):
    """How often the matcher ranks a hand-mapped control in the top k for a requirement."""
    matcher, vectors = _fit(controls, frameworks)
    out = {}
    for key, framework in frameworks.items():
        hits = total = 0
        chance = 0.0
        for rid, summary in framework.requirements.items():
            truth = {c.id for c in controls.values() if rid in c.maps.get(key, [])}
            if not truth:
                continue
            target = matcher.vector(summary)
            ranked = sorted(vectors, key=lambda c: (-matcher.score(vectors[c], target), c))[:k]
            hits += bool(truth & set(ranked))
            total += 1
            n = len(vectors)
            chance += 1 - math.comb(n - len(truth), k) / math.comb(n, k)
        if total:
            out[key] = {"hits": hits, "total": total, "rate": hits / total, "chance": chance / total}
    return out
