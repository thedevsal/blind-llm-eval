"""Blind A/B grading.

`make` hides which system wrote which answer: each item shows X and Y in a random order, the
items themselves are shuffled, and the mapping goes into a separate key file. The sheet carries
a sha256 commitment to that key, so the key cannot be edited or swapped after grading.
`reveal` refuses until every item has a grade, then checks the commitment and unblinds.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from random import Random

from .io import EvalError, by_id
from .stats import sign_test, wilson

CHOICES = ("X", "Y", "tie")


def _canonical(key: dict) -> bytes:
    return json.dumps(key, sort_keys=True, separators=(",", ":")).encode()


def make(prompts: list[dict], a: list[dict], b: list[dict], label_a: str, label_b: str,
         seed: int | None = None) -> tuple[dict, dict]:
    pa, pb = by_id(a), by_id(b)
    missing = [p["id"] for p in prompts if p["id"] not in pa or p["id"] not in pb]
    if missing:
        raise EvalError(f"each prompt needs an answer from both systems; missing: {', '.join(missing)}")
    rng = Random(seed) if seed is not None else Random(secrets.randbits(128))
    salt = f"{rng.getrandbits(128):032x}"
    order = [p["id"] for p in prompts]
    rng.shuffle(order)
    prompt = by_id(prompts)
    items, mapping = [], {}
    for pid in order:
        a_first = rng.random() < 0.5
        x, y = (pa[pid], pb[pid]) if a_first else (pb[pid], pa[pid])
        mapping[pid] = "AB" if a_first else "BA"
        items.append({"id": pid, "prompt": prompt[pid]["prompt"], "X": x["answer"], "Y": y["answer"]})
    key = {"salt": salt, "labels": {"A": label_a, "B": label_b}, "map": mapping}
    sheet = {"format": "blindeval-sheet/1", "commitment": hashlib.sha256(_canonical(key)).hexdigest(),
             "items": items}
    return sheet, key


def check_grades(sheet: dict, grades: list[dict]) -> None:
    ids = {it["id"] for it in sheet["items"]}
    got = {g["id"] for g in grades}
    bad = [g["id"] for g in grades if g.get("choice") not in CHOICES]
    if bad:
        raise EvalError(f"grades must be one of {CHOICES}; bad: {', '.join(bad)}")
    if got - ids:
        raise EvalError(f"grades for items not on the sheet: {', '.join(sorted(got - ids))}")
    if ids - got:
        raise EvalError(f"{len(ids - got)} items are not graded yet; the key stays sealed until all are")


def reveal(sheet: dict, key: dict, grades: list[dict], baseline: str | None = None) -> dict:
    """Unblind one rater's grades. With `baseline` ("A" or "B"), the other side is the candidate
    and any item where the baseline won is a regression."""
    check_grades(sheet, grades)
    if hashlib.sha256(_canonical(key)).hexdigest() != sheet["commitment"]:
        raise EvalError("the key does not match the sheet's commitment: it was edited or belongs to another sheet")
    if baseline not in (None, "A", "B"):
        raise EvalError("baseline must be A or B")
    outcome: dict[str, str] = {}
    for g in grades:
        if g["choice"] == "tie":
            outcome[g["id"]] = "tie"
        else:
            order = key["map"][g["id"]]
            outcome[g["id"]] = order[0] if g["choice"] == "X" else order[1]
    wins_a = sum(v == "A" for v in outcome.values())
    wins_b = sum(v == "B" for v in outcome.values())
    ties = len(outcome) - wins_a - wins_b
    lo, hi = wilson(wins_b, wins_a + wins_b)
    report = {
        "labels": key["labels"], "items": len(outcome), "wins": {"A": wins_a, "B": wins_b}, "ties": ties,
        "b_win_rate": wins_b / (wins_a + wins_b) if wins_a + wins_b else None, "b_win_rate_ci95": [lo, hi],
        "sign_test_p": sign_test(wins_a, wins_b), "outcome": dict(sorted(outcome.items())),
    }
    if baseline:
        cand = "B" if baseline == "A" else "A"
        report["baseline"] = baseline
        report["regressions"] = sorted(i for i, v in outcome.items() if v == baseline)
        report["improvements"] = sorted(i for i, v in outcome.items() if v == cand)
    return report

