import json
import subprocess
import sys
from pathlib import Path

import pytest

from blindeval import exam
from blindeval.io import EvalError, read_jsonl, write_jsonl

REPO = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("answer,accept,how,ok", [
    ("  canberra. ", ["Canberra"], "exact", True),
    ("Canberra, Australia", ["Canberra"], "exact", False),
    ("The answer is Canberra", ["Canberra"], "contains", True),
    ("Canberras", ["Canberra"], "contains", False),
    ("350 cm", ["350"], "number", True),
    ("1,250", ["1250"], "number", True),
    ("350 or 35", ["350"], "number", False),  # hedging between two numbers is not an answer
])
def test_matching(answer, accept, how, ok):
    assert exam.matches(answer, accept, how) is ok


def test_grade_and_diff():
    key = [{"id": "a", "accept": ["1"], "match": "number"}, {"id": "b", "accept": ["x"]}, {"id": "c", "accept": ["y"]}]
    g1 = exam.grade(key, [{"id": "a", "answer": "1"}, {"id": "b", "answer": "no"}])
    assert g1["passed"] == 1 and g1["failing"] == ["b", "c"]  # a missing answer fails
    g2 = exam.grade(key, [{"id": "a", "answer": "2"}, {"id": "b", "answer": "x"}])
    assert exam.diff(g1, g2) == {"fixed": ["b"], "broken": ["a"], "still_failing": ["c"]}
    with pytest.raises(EvalError, match="not in the key"):
        exam.grade(key, [{"id": "zzz", "answer": "1"}])


@pytest.fixture
def sealed(tmp_path):
    ex = tmp_path / "heldout.jsonl"
    write_jsonl(ex, read_jsonl(REPO / "data" / "heldout.jsonl"))
    rows = read_jsonl(ex)
    return ex, rows, exam.seal(ex, rows), tmp_path / "exams.log"


def test_heldout_items_never_enter_tuning(sealed):
    ex, rows, lock, _ = sealed
    with pytest.raises(EvalError, match="never used for tuning"):
        exam.refuse_heldout(lock, read_jsonl(REPO / "data" / "tune.jsonl") + rows[:1], "tuning set")
    exam.refuse_heldout(lock, read_jsonl(REPO / "data" / "tune.jsonl"), "tuning set")


def test_exam_is_taken_once(sealed):
    ex, rows, lock, log = sealed
    answers = [{"id": r["id"], "answer": r["accept"][0]} for r in rows]
    r = exam.take(lock, ex, rows, {"v1": answers, "v2": answers}, log)
    assert r["candidates"]["v1"]["accuracy"] == 1.0 and r["paired"]["diff"] == 0
    with pytest.raises(EvalError, match="already taken"):
        exam.take(lock, ex, rows, {"v3": answers}, log)
    assert exam.take(lock, ex, rows, {"v3": answers}, log, retake=True)["retake"] is True
    assert [json.loads(x)["retake"] for x in log.read_text().splitlines()] == [False, True]


def test_edited_exam_is_refused(sealed):
    ex, rows, lock, log = sealed
    ex.write_text(ex.read_text().replace("Nairobi", "Mombasa"))
    with pytest.raises(EvalError, match="changed since it was sealed"):
        exam.take(lock, ex, rows, {"v1": []}, log)


def test_tune_and_heldout_sets_do_not_overlap():
    tune = {r["prompt"] for r in read_jsonl(REPO / "data" / "tune.jsonl")}
    held = {r["prompt"] for r in read_jsonl(REPO / "data" / "heldout.jsonl")}
    assert not tune & held


def test_demo_transcript_matches_committed_output():
    env = {"PATH": f"{Path(sys.executable).parent}:/usr/bin:/bin"}
    out = subprocess.run(["bash", str(REPO / "demo" / "run_demo.sh")], capture_output=True, text=True, env=env).stdout
    assert out == (REPO / "docs" / "demo-output.txt").read_text(encoding="utf-8")


def test_labeler_is_static_and_never_injects_html():
    page = (REPO / "labeler" / "index.html").read_text(encoding="utf-8")
    assert "innerHTML" not in page and "eval(" not in page and "fetch(" not in page
    assert "http://" not in page and "https://" not in page  # single file, no network
    assert "default-src 'none'" in page
