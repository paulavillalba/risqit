"""Statistical tests on SYNTHETIC inputs with a known outcome (no real results)."""

import itertools

import numpy as np
import pandas as pd
import pytest
from scipy import stats as sps

from risqit_exp import stats as st


def test_wilcoxon_exact_matches_scipy_without_ties():
    rng = np.random.default_rng(0)
    for n in (6, 8, 12, 20):
        d = rng.normal(0.01, 0.02, n)
        ours = st.wilcoxon_exact(d)["p"]
        ref = sps.wilcoxon(d, method="exact").pvalue
        assert ours == pytest.approx(ref, abs=1e-12)


def test_wilcoxon_exact_with_ties_and_zeros_matches_brute_force():
    d = np.array([0.0, 0.01, -0.01, 0.02, 0.02, -0.03, 0.04, 0.0, 0.05])
    ranks = sps.rankdata(np.abs(d))
    t_obs = ranks[d > 0].sum() + 0.5 * ranks[d == 0].sum()
    nz = d != 0
    fixed = 0.5 * ranks[~nz].sum()
    sums = [
        fixed + sum(r for r, s in zip(ranks[nz], signs, strict=True) if s)
        for signs in itertools.product([0, 1], repeat=int(nz.sum()))
    ]
    center = ranks[nz].sum() / 2 + fixed
    brute = np.mean(np.abs(np.array(sums) - center) >= abs(t_obs - center) - 1e-9)
    assert st.wilcoxon_exact(d, "zsplit")["p"] == pytest.approx(brute)
    assert st.wilcoxon_exact(d)["ceros"] == 2


def test_minimum_exact_p_with_eight_conditions():
    d = np.linspace(0.01, 0.08, 8)  # all positive: the most extreme case
    assert st.wilcoxon_exact(d)["p"] == pytest.approx(2 / 2**8)
    assert st.rank_biserial(d) == 1.0


def test_hodges_lehmann_and_exact_ci():
    d = np.array([0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0])
    hl, lo, hi = st.hodges_lehmann(d)
    assert hl == pytest.approx(np.median(d))  # symmetric sample
    assert lo < hl < hi
    # n = 10, alpha = .05: critical lower count 8 (tables) -> CI = [W(9), W(47)]
    i, j = np.triu_indices(10)
    walsh = np.sort((d[i] + d[j]) / 2)
    assert (lo, hi) == (walsh[8], walsh[len(walsh) - 9])


def test_friedman_dominant_model_and_iman_davenport():
    rng = np.random.default_rng(1)
    x = rng.normal(0.8, 0.01, size=(20, 4))
    x[:, 2] += 0.1  # third model always best
    fr = st.friedman(pd.DataFrame(x, columns=list(st.MODELS)))
    assert fr["rangos"]["qsvc"] == 1.0
    assert fr["p_friedman"] < 1e-4 and fr["p_iman_davenport"] < fr["p_friedman"]
    assert fr["diferencia_critica"] == pytest.approx(2.569 * np.sqrt(4 * 5 / (6 * 20)))


def test_bayesian_signed_rank_equivalence_and_dominance():
    same = np.zeros(8)
    eq = st.bayesian_signed_rank(same, rope=0.01)
    assert eq["p_equivalentes"] > 0.99
    better = np.full(20, 0.05) + np.linspace(0, 0.01, 20)
    dom = st.bayesian_signed_rank(better, rope=0.01)
    assert dom["p_derecha"] > 0.99
    assert sum(dom.values()) == pytest.approx(1.0)


def test_bootstrap_identical_models_and_dominant_model():
    rng = np.random.default_rng(2)
    classes = ["Benigno", "Ataque"]
    y = rng.choice(classes, 2000, p=[0.8, 0.2])
    flip = rng.random(2000) < 0.2
    noisy = np.where(flip, np.where(y == "Benigno", "Ataque", "Benigno"), y)
    boot = st.bootstrap_f1(y, {"a": noisy, "b": noisy.copy(), "c": y}, classes, b=999)
    assert np.array_equal(boot["a"], boot["b"])
    p_same, _, _ = st.bootstrap_p(0.0, boot["a"] - boot["b"])
    assert p_same == 1.0
    obs = st._f1_from_pred(y, y, classes) - st._f1_from_pred(y, noisy, classes)
    p, lo, hi = st.bootstrap_p(obs, boot["c"] - boot["a"])
    assert p == pytest.approx(1 / 1000) and lo > 0
    assert st._f1_from_pred(y, noisy, classes) == pytest.approx(
        __import__("sklearn.metrics").metrics.f1_score(y, noisy, average="macro")
    )


def test_mcnemar_counts_discordant_pairs():
    y = np.array(["A"] * 10)
    a = np.array(["A"] * 10)
    b = np.array(["A"] * 2 + ["B"] * 8)
    mc = st.mcnemar_exact(y, a, b)
    assert (mc["solo_a_acierta"], mc["solo_b_acierta"]) == (8, 0)
    assert mc["p"] == pytest.approx(2 / 2**8)


def test_tost_equivalent_when_differences_are_tiny():
    d = np.array([0.001, -0.001, 0.0005, -0.0005, 0.0, 0.001, -0.001, 0.0])
    assert st.tost_paired(d, 0.01)["p_tost"] < 0.05
    assert st.tost_paired(d + 0.05, 0.01)["p_tost"] > 0.5


def test_spearman_exact_small_n():
    rho, p = st.spearman_exact([0.05, 0.1, 0.2, 0.5], [0.4, 0.3, 0.2, 0.1])
    assert rho == -1.0 and p == pytest.approx(2 / 24)
    rho, p = st.spearman_exact(np.arange(20), np.arange(20) ** 2)
    assert rho == 1.0 and p < 1e-6


def test_imbalance_wilcoxon_pools_the_six_conditions_per_model():
    rows = []
    for i, cond in enumerate(["b1", "b2", "b3", "b4", "b5", "m1"]):
        for key in st.MODELS:
            for r in range(2):
                gain = 0.01 * (i + 1) if key == "rf" else 0.0
                rows.append(
                    {
                        "clave": key,
                        "condicion": cond,
                        "repeticion": r,
                        "dif_f1_macro": gain,
                        "dif_recall_ataque": gain,
                    }
                )
    out = st.imbalance_wilcoxon(pd.DataFrame(rows))
    rf = out[(out["modelo"] == "Random Forest") & (out["metrica"] == "f1_macro")].iloc[0]
    assert rf["N"] == 6 and rf["p_exacto"] == pytest.approx(2 / 2**6)
    assert rf["ponderado_mejor_en"] == 6
    xgb = out[(out["modelo"] == "XGBoost") & (out["metrica"] == "f1_macro")].iloc[0]
    assert xgb["p_exacto"] == 1.0
