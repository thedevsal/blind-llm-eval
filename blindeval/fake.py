"""A fake model and a fake rater, so the whole toolkit can be demonstrated offline.

The fake model reads the answer key (that is what makes it fake) and answers correctly with a
fixed probability per item, decided by a hash, so runs are reproducible without any model.
"""

from __future__ import annotations

import hashlib

WRONG = {"number": lambda a: str(int(float(a)) + 1), "exact": lambda a: a[::-1].capitalize(),
         "contains": lambda a: "I am not sure"}


def _u(*parts: object) -> float:
    h = hashlib.sha256("|".join(map(str, parts)).encode()).digest()
    return int.from_bytes(h[:8], "big") / 2**64


def answer(item: dict, model: str, skill: float) -> str:
    right = item["accept"][0]
    return right if _u(model, item["id"]) < skill else WRONG[item.get("match", "exact")](right)


def rater_choice(item_ok_x: bool, item_ok_y: bool, rater: str, item_id: str, noise: float) -> str:
    """A rater who prefers the correct answer, ties when both or neither are, and errs `noise` of the time."""
    choice = "tie" if item_ok_x == item_ok_y else ("X" if item_ok_x else "Y")
    if _u("rater", rater, item_id) < noise:
        choice = {"X": "Y", "Y": "tie", "tie": "X"}[choice]
    return choice
