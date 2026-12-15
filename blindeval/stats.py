"""Small, dependency-free statistics. Every score is reported with an interval, never alone."""

from __future__ import annotations

import math
import random
from collections import Counter

Z95 = 1.959963984540054


def wilson(k: int, n: int, z: float = Z95) -> tuple[float, float]:
    """Wilson score interval for a proportion. Honest at small n, unlike p +/- 1.96 * se."""
    if n == 0:
        return 0.0, 1.0
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def sign_test(wins: int, losses: int) -> float:
    """Two-sided exact binomial p-value for wins vs losses (ties dropped)."""
    n = wins + losses
    if n == 0:
        return 1.0
    k = min(wins, losses)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2**n
    return min(1.0, 2 * tail)


def paired_bootstrap(a: list[int], b: list[int], seed: int = 0, reps: int = 4000) -> tuple[float, float, float]:
    """Mean of b - a over the same items, with a 95% percentile bootstrap interval."""
    if len(a) != len(b) or not a:
        raise ValueError("paired bootstrap needs two equal, non-empty lists")
    diffs = [y - x for x, y in zip(a, b, strict=True)]
    rng = random.Random(seed)
    n = len(diffs)
    means = sorted(sum(diffs[rng.randrange(n)] for _ in range(n)) / n for _ in range(reps))
    return sum(diffs) / n, means[int(0.025 * reps)], means[int(0.975 * reps) - 1]


def cohen_kappa(r1: list[str], r2: list[str]) -> float:
    if len(r1) != len(r2) or not r1:
        raise ValueError("kappa needs two equal, non-empty lists")
    n = len(r1)
    po = sum(x == y for x, y in zip(r1, r2, strict=True)) / n
    c1, c2 = Counter(r1), Counter(r2)
    pe = sum(c1[k] * c2[k] for k in set(c1) | set(c2)) / (n * n)
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def fleiss_kappa(table: list[list[str]]) -> float:
    """table[item] = the labels every rater gave that item (same number of raters per item)."""
    m = len(table[0])
    if m < 2 or any(len(row) != m for row in table):
        raise ValueError("Fleiss' kappa needs the same number (>= 2) of ratings per item")
    n = len(table)
    cats = sorted({x for row in table for x in row})
    counts = [Counter(row) for row in table]
    p_i = [(sum(c[k] ** 2 for k in cats) - m) / (m * (m - 1)) for c in counts]
    p_j = [sum(c[k] for c in counts) / (n * m) for k in cats]
    pbar, pe = sum(p_i) / n, sum(p * p for p in p_j)
    return 1.0 if pe == 1 else (pbar - pe) / (1 - pe)


def kappa_words(k: float) -> str:
    """Landis and Koch's labels: a rough guide, not a pass mark."""
    for limit, word in ((0, "poor"), (0.2, "slight"), (0.4, "fair"), (0.6, "moderate"), (0.8, "substantial")):
        if k <= limit:
            return word
    return "almost perfect"
