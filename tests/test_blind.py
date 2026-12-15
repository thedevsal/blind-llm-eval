import json

import pytest

from blindeval import blind
from blindeval.io import EvalError

PROMPTS = [{"id": f"q{i}", "prompt": f"question {i}"} for i in range(40)]
A = [{"id": p["id"], "answer": f"a{p['id']}"} for p in PROMPTS]
B = [{"id": p["id"], "answer": f"b{p['id']}"} for p in PROMPTS]


def sheet_key(seed=1):
    return blind.make(PROMPTS, A, B, "prod", "cand", seed=seed)


def test_sheet_is_blind():
    sheet, key = sheet_key()
    text = json.dumps(sheet)
    assert "prod" not in text and "cand" not in text and "map" not in text
    positions = {sheet_item["X"].startswith("a") for sheet_item in sheet["items"]}
    assert positions == {True, False}  # A appears on both sides
    assert [it["id"] for it in sheet["items"]] != [p["id"] for p in PROMPTS]  # item order shuffled too


def test_unseeded_sheets_differ():
    assert blind.make(PROMPTS, A, B, "a", "b")[0]["commitment"] != blind.make(PROMPTS, A, B, "a", "b")[0]["commitment"]


def test_reveal_maps_choices_back_to_systems():
    sheet, key = sheet_key()
    grades = [{"id": it["id"], "choice": "X" if it["X"].startswith("b") else "Y"} for it in sheet["items"]]
    r = blind.reveal(sheet, key, grades, baseline="A")
    assert r["wins"] == {"A": 0, "B": 40} and r["regressions"] == []
    grades[0]["choice"] = "tie"
    grades[1]["choice"] = "Y" if grades[1]["choice"] == "X" else "X"
    r = blind.reveal(sheet, key, grades, baseline="A")
    assert r["ties"] == 1 and r["regressions"] == [grades[1]["id"]]


def test_key_stays_sealed_until_grading_is_complete():
    sheet, key = sheet_key()
    grades = [{"id": it["id"], "choice": "tie"} for it in sheet["items"][:-1]]
    with pytest.raises(EvalError, match="1 items are not graded yet"):
        blind.reveal(sheet, key, grades)


def test_edited_or_swapped_key_is_refused():
    sheet, key = sheet_key()
    grades = [{"id": it["id"], "choice": "X"} for it in sheet["items"]]
    first = next(iter(key["map"]))
    key["map"][first] = "BA" if key["map"][first] == "AB" else "AB"
    with pytest.raises(EvalError, match="commitment"):
        blind.reveal(sheet, key, grades)
    with pytest.raises(EvalError, match="commitment"):
        blind.reveal(sheet, sheet_key(seed=2)[1], grades)


def test_bad_choices_and_missing_answers_are_refused():
    sheet, key = sheet_key()
    with pytest.raises(EvalError, match="must be one of"):
        blind.reveal(sheet, key, [{"id": it["id"], "choice": "A"} for it in sheet["items"]])
    with pytest.raises(EvalError, match="missing: q0"):
        blind.make(PROMPTS, A[1:], B, "a", "b")
