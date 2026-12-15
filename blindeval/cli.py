"""blindeval: blind A/B grading, production baselines, held-out exams, agreement, intervals."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import blind, exam, fake
from .io import EvalError, by_id, read_jsonl, write_jsonl
from .stats import cohen_kappa, fleiss_kappa, kappa_words


def pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def ci(pair: list[float]) -> str:
    return f"[{pct(pair[0])}, {pct(pair[1])}]"


def load_json(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save_json(path: str, obj: dict) -> None:
    Path(path).write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


# ------------------------------------------------------------------ commands


def cmd_fake_answer(a) -> int:
    rows = [{"id": r["id"], "answer": fake.answer(r, a.model, a.skill)} for r in read_jsonl(a.data)]
    write_jsonl(a.out, rows)
    print(f"{a.model}: {len(rows)} answers -> {a.out}")
    return 0


def cmd_fake_rate(a) -> int:
    key = by_id(read_jsonl(a.key_data))
    rows = []
    for it in load_json(a.sheet)["items"]:
        k = key[it["id"]]
        ok_x, ok_y = (exam.matches(it[s], k["accept"], k.get("match", "exact")) for s in ("X", "Y"))
        rows.append({"id": it["id"], "choice": fake.rater_choice(ok_x, ok_y, a.rater, it["id"], a.noise),
                     "rater": a.rater})
    write_jsonl(a.out, rows)
    print(f"rater {a.rater}: {len(rows)} grades -> {a.out}")
    return 0


def cmd_blind_make(a) -> int:
    sheet, key = blind.make(read_jsonl(a.prompts), read_jsonl(a.a), read_jsonl(a.b), a.label_a, a.label_b, a.seed)
    save_json(a.sheet, sheet)
    save_json(a.key, key)
    print(f"sheet: {len(sheet['items'])} items, X/Y shuffled -> {a.sheet}  (give this to the graders)")
    print(f"key:   sealed, commitment {sheet['commitment'][:16]} -> {a.key}  (keep this away from them)")
    return 0


def cmd_blind_reveal(a) -> int:
    r = blind.reveal(load_json(a.sheet), load_json(a.key), read_jsonl(a.grades), a.baseline)
    la, lb = r["labels"]["A"], r["labels"]["B"]
    print(f"commitment ok; {r['items']} items graded")
    print(f"  A {la}: {r['wins']['A']} wins   B {lb}: {r['wins']['B']} wins   ties: {r['ties']}")
    if r["b_win_rate"] is not None:
        print(f"  {lb} wins {pct(r['b_win_rate'])} of decided items, 95% CI {ci(r['b_win_rate_ci95'])}, "
              f"sign test p = {r['sign_test_p']:.3f}")
    if not a.baseline:
        return 0
    base = r["labels"][a.baseline]
    print(f"  against production ({base}): {len(r['improvements'])} better, {len(r['regressions'])} worse")
    if r["regressions"]:
        print(f"  regressions: {', '.join(r['regressions'])}")
    if len(r["regressions"]) > a.max_regressions:
        print(f"GATE FAIL: {len(r['regressions'])} regressions > allowed {a.max_regressions}. "
              "Winning on average does not excuse breaking answers that work today.")
        return 1
    print(f"GATE PASS: {len(r['regressions'])} regressions <= allowed {a.max_regressions}")
    return 0


def cmd_agreement(a) -> int:
    sheet = load_json(a.sheet)
    raters = []
    for path in a.grades:
        g = read_jsonl(path)
        blind.check_grades(sheet, g)
        raters.append((g[0].get("rater", path), by_id(g)))
    ids = sorted(it["id"] for it in sheet["items"])
    table = [[r[i]["choice"] for _, r in raters] for i in ids]
    agree = sum(len(set(row)) == 1 for row in table) / len(table)
    print(f"{len(raters)} raters x {len(ids)} items (choices compared blind, before any reveal)")
    print(f"  all agree on {pct(agree)} of items")
    if len(raters) == 2:
        k = cohen_kappa([row[0] for row in table], [row[1] for row in table])
        print(f"  Cohen's kappa {k:.3f} ({kappa_words(k)})")
    k = fleiss_kappa(table)
    print(f"  Fleiss' kappa {k:.3f} ({kappa_words(k)})")
    split = [i for i, row in zip(ids, table, strict=True) if len(set(row)) > 1]
    if split:
        print(f"  disagreements to discuss before trusting the key: {', '.join(split)}")
    return 0


def cmd_grade(a) -> int:
    answers = read_jsonl(a.answers)
    if a.lock:
        exam.refuse_heldout(load_json(a.lock), answers, a.answers)
        exam.refuse_heldout(load_json(a.lock), read_jsonl(a.key), a.key)
    r = exam.grade(read_jsonl(a.key), answers)
    print(f"{a.answers}: {r['passed']}/{r['items']} = {pct(r['accuracy'])}, 95% CI {ci(r['ci95'])}")
    if r["failing"]:
        print(f"  failing: {', '.join(r['failing'])}")
    if a.out:
        save_json(a.out, r)
    return 0


def cmd_diff(a) -> int:
    d = exam.diff(load_json(a.old), load_json(a.new))
    for k in ("fixed", "broken", "still_failing"):
        print(f"  {k:<14}{len(d[k]):>3}  {', '.join(d[k])}")
    if d["broken"]:
        print("FAIL: the change broke items that passed. Fix only the failing cases; leave working ones alone.")
        return 1
    return 0


def cmd_exam_seal(a) -> int:
    lock = exam.seal(a.exam, read_jsonl(a.exam))
    save_json(a.lock, lock)
    print(f"sealed {lock['exam']}: {len(lock['ids'])} items, sha256 {lock['sha256'][:16]} -> {a.lock}")
    return 0


def cmd_exam_take(a) -> int:
    cands = {}
    for spec in a.candidates:
        name, _, path = spec.partition("=")
        if not path:
            raise EvalError(f"candidates are NAME=answers.jsonl, got {spec!r}")
        cands[name] = read_jsonl(path)
    r = exam.take(load_json(a.lock), a.exam, read_jsonl(a.exam), cands, a.log, a.retake)
    if r["retake"]:
        print("RETAKE: this exam has been seen before. These scores are no longer held-out evidence.")
    print(f"held-out exam {r['exam']} (sha256 {r['sha256'][:16]}), all candidates in one take:")
    for name, g in r["candidates"].items():
        print(f"  {name:<12}{g['passed']:>3}/{g['items']} = {pct(g['accuracy']):>6}, 95% CI {ci(g['ci95'])}")
    if "paired" in r:
        p = r["paired"]
        print(f"  {p['b']} - {p['a']}: {100 * p['diff']:+.1f} points, paired bootstrap 95% CI "
              f"[{100 * p['ci95'][0]:+.1f}, {100 * p['ci95'][1]:+.1f}]")
        if p["ci95"][0] <= 0 <= p["ci95"][1]:
            print("  the interval includes 0: this exam cannot tell the two apart")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="blindeval", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    f = sub.add_parser("fake", help="offline fake model and rater for demos").add_subparsers(dest="f", required=True)
    p = f.add_parser("answer")
    p.add_argument("data")
    p.add_argument("--model", required=True)
    p.add_argument("--skill", type=float, required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_fake_answer)
    p = f.add_parser("rate")
    p.add_argument("sheet")
    p.add_argument("--key-data", required=True)
    p.add_argument("--rater", required=True)
    p.add_argument("--noise", type=float, default=0.1)
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_fake_rate)

    b = sub.add_parser("blind", help="blind A/B sheets").add_subparsers(dest="b", required=True)
    p = b.add_parser("make")
    p.add_argument("--prompts", required=True)
    p.add_argument("--a", required=True)
    p.add_argument("--b", required=True)
    p.add_argument("--label-a", default="A")
    p.add_argument("--label-b", default="B")
    p.add_argument("--sheet", required=True)
    p.add_argument("--key", required=True)
    p.add_argument("--seed", type=int, help="only for reproducible demos and tests")
    p.set_defaults(fn=cmd_blind_make)
    p = b.add_parser("reveal")
    p.add_argument("--sheet", required=True)
    p.add_argument("--key", required=True)
    p.add_argument("--grades", required=True)
    p.add_argument("--baseline", choices=["A", "B"], help="the side that is in production today")
    p.add_argument("--max-regressions", type=int, default=0)
    p.set_defaults(fn=cmd_blind_reveal)

    p = sub.add_parser("agreement", help="inter-rater agreement on one sheet")
    p.add_argument("--sheet", required=True)
    p.add_argument("grades", nargs="+")
    p.set_defaults(fn=cmd_agreement)

    p = sub.add_parser("grade", help="grade answers against a key (the tuning loop)")
    p.add_argument("--key", required=True)
    p.add_argument("answers")
    p.add_argument("--lock", help="held-out lock: refuse any held-out item")
    p.add_argument("--out")
    p.set_defaults(fn=cmd_grade)

    p = sub.add_parser("diff", help="fixed / broken / still failing between two graded runs")
    p.add_argument("old")
    p.add_argument("new")
    p.set_defaults(fn=cmd_diff)

    e = sub.add_parser("exam", help="sealed held-out exams").add_subparsers(dest="e", required=True)
    p = e.add_parser("seal")
    p.add_argument("exam")
    p.add_argument("--lock", required=True)
    p.set_defaults(fn=cmd_exam_seal)
    p = e.add_parser("take")
    p.add_argument("--lock", required=True)
    p.add_argument("--exam", required=True)
    p.add_argument("--log", required=True)
    p.add_argument("--retake", action="store_true")
    p.add_argument("candidates", nargs="+", help="NAME=answers.jsonl")
    p.set_defaults(fn=cmd_exam_take)

    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except EvalError as err:
        print(f"REFUSED: {err}", file=sys.stderr)
        return 2
    except (OSError, ValueError, KeyError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
