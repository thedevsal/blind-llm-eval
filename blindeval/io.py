from __future__ import annotations

import json
from pathlib import Path


class EvalError(Exception):
    """A refusal: the evaluation would not be honest, so nothing is produced."""


def read_jsonl(path: str | Path) -> list[dict]:
    rows = []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as e:
                raise EvalError(f"{path} line {n}: not JSON ({e.msg})") from None
    ids = [r.get("id") for r in rows]
    if None in ids or len(set(ids)) != len(ids):
        raise EvalError(f"{path}: every row needs a unique id")
    return rows


def write_jsonl(path: str | Path, rows: list[dict]) -> None:
    Path(path).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def by_id(rows: list[dict]) -> dict[str, dict]:
    return {r["id"]: r for r in rows}
