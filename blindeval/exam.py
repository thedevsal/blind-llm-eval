"""Grading against an answer key, and held-out exams that are never used for tuning.

A held-out exam is sealed once: its sha256 and item ids go into a lock file. From then on:
- `grade` (the tuning loop) refuses any answer set that touches a held-out id;
- `take` runs the exam for every candidate at once, logs it, and refuses a second take,
  because once you have seen held-out results, every later change is tuned on them.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import unicodedata
from pathlib import Path

from .io import EvalError, by_id
from .stats import paired_bootstrap, wilson

MATCHERS = ("exact", "contains", "number")
NUMBER = re.compile(r"-?\d+(?:[.,]\d+)?")


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", str(text)).casefold()
    return " ".join(re.sub(r"[^\w\s.-]", " ", text).split()).strip(" .")


def matches(answer: str, accept: list[str], how: str) -> bool:
    if how == "exact":
        return normalise(answer) in {normalise(a) for a in accept}
    if how == "contains":
        a = f" {normalise(answer)} "
        return any(f" {normalise(x)} " in a for x in accept)
    if how == "number":
        nums = NUMBER.findall(str(answer).replace(",", ""))
        return len(nums) == 1 and any(float(nums[0]) == float(x) for x in accept)
    raise EvalError(f"unknown match {how!r}; use one of {MATCHERS}")


def grade(key: list[dict], answers: list[dict]) -> dict:
    """Pass/fail per item. An item with no answer fails; answers for unknown ids are refused."""
    k, ans = by_id(key), by_id(answers)
    extra = sorted(set(ans) - set(k))
    if extra:
        raise EvalError(f"answers for ids not in the key: {', '.join(extra)}")
    results = {i: bool(i in ans and matches(ans[i]["answer"], row["accept"], row.get("match", "exact")))
               for i, row in k.items()}
    passed = sum(results.values())
    return {"items": len(results), "passed": passed, "accuracy": passed / len(results) if results else 0.0,
            "ci95": list(wilson(passed, len(results))), "results": dict(sorted(results.items())),
            "failing": sorted(i for i, ok in results.items() if not ok)}


def diff(old: dict, new: dict) -> dict:
    """What changed between two graded runs of the same key: fix only what fails, break nothing."""
    if set(old["results"]) != set(new["results"]):
        raise EvalError("the two runs were graded on different items")
    o, n = old["results"], new["results"]
    return {"fixed": sorted(i for i in o if not o[i] and n[i]),
            "broken": sorted(i for i in o if o[i] and not n[i]),
            "still_failing": sorted(i for i in o if not o[i] and not n[i])}


# ------------------------------------------------------------------ held-out


def file_sha(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def seal(exam_path: str | Path, exam: list[dict]) -> dict:
    return {"format": "blindeval-lock/1", "exam": Path(exam_path).name, "sha256": file_sha(exam_path),
            "ids": sorted(r["id"] for r in exam)}


def refuse_heldout(lock: dict, rows: list[dict], what: str) -> None:
    leaked = sorted({r["id"] for r in rows} & set(lock["ids"]))
    if leaked:
        raise EvalError(f"{what} contains {len(leaked)} held-out item(s) ({', '.join(leaked[:5])}); "
                        "held-out items are never used for tuning")


def take(lock: dict, exam_path: str | Path, exam: list[dict], candidates: dict[str, list[dict]],
         log_path: str | Path, retake: bool = False) -> dict:
    if file_sha(exam_path) != lock["sha256"]:
        raise EvalError("the exam file changed since it was sealed; seal a new exam instead of editing this one")
    log = Path(log_path)
    past = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines() if x.strip()] if log.exists() else []
    taken = [p for p in past if p["sha256"] == lock["sha256"]]
    if taken and not retake:
        raise EvalError(f"this held-out exam was already taken on {taken[0]['at']} by "
                        f"{', '.join(taken[0]['candidates'])}. A second take is tuning on it: "
                        "write a fresh exam, or pass --retake to get a report marked RETAKE")
    results = {name: grade(exam, ans) for name, ans in candidates.items()}
    report = {"exam": lock["exam"], "sha256": lock["sha256"], "retake": bool(taken), "candidates": results}
    names = list(results)
    if len(names) == 2:
        a, b = (results[n]["results"] for n in names)
        ids = sorted(a)
        mean, lo, hi = paired_bootstrap([int(a[i]) for i in ids], [int(b[i]) for i in ids])
        report["paired"] = {"a": names[0], "b": names[1], "diff": mean, "ci95": [lo, hi]}
    with log.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"sha256": lock["sha256"], "exam": lock["exam"], "candidates": names,
                            "at": dt.date.today().isoformat(), "retake": bool(taken)}) + "\n")
    return report
