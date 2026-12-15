import pytest

from blindeval.stats import cohen_kappa, fleiss_kappa, paired_bootstrap, sign_test, wilson


def test_wilson_known_values():
    lo, hi = wilson(8, 10)
    assert (round(lo, 4), round(hi, 4)) == (0.4902, 0.9433)
    assert wilson(0, 0) == (0.0, 1.0)
    lo, hi = wilson(10, 10)
    assert hi == pytest.approx(1.0) and lo < 0.75  # a perfect small sample is still uncertain


def test_sign_test():
    assert sign_test(0, 0) == 1.0
    assert sign_test(5, 0) == pytest.approx(0.0625)
    assert sign_test(3, 3) == 1.0


def test_cohen_kappa_textbook_example():
    # 50 items: both yes 20, both no 15, r1 yes/r2 no 5, r1 no/r2 yes 10 -> kappa 0.4
    r1 = ["y"] * 20 + ["n"] * 15 + ["y"] * 5 + ["n"] * 10
    r2 = ["y"] * 20 + ["n"] * 15 + ["n"] * 5 + ["y"] * 10
    assert cohen_kappa(r1, r2) == pytest.approx(0.4)
    assert cohen_kappa(["a", "b"], ["a", "b"]) == 1.0


def test_fleiss_matches_cohen_scale_and_perfect_agreement():
    assert fleiss_kappa([["a", "a", "a"], ["b", "b", "b"]]) == 1.0
    assert fleiss_kappa([["a", "b"], ["b", "a"]]) < 0
    with pytest.raises(ValueError):
        fleiss_kappa([["a"], ["b"]])


def test_paired_bootstrap_is_reproducible_and_brackets_the_mean():
    a, b = [1, 0, 1, 1, 0, 0, 1, 0], [1, 1, 1, 1, 0, 1, 1, 0]
    m, lo, hi = paired_bootstrap(a, b, seed=3)
    assert m == 0.25 and lo <= m <= hi
    assert paired_bootstrap(a, b, seed=3) == (m, lo, hi)
