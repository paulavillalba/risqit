"""Statistical tests of increment 3 (P28), computed only from stored results (no retraining).

Main comparison: RF, XGBoost (original grid) and QSVC, SVM control (extended grid, P25),
all in runs/. Test-set metrics only; CV never enters the inference.

Primary, per task:
* Friedman (+ Iman-Davenport F) over condition means, 4 models (and 3 paradigms as
  sensitivity, without the SVM control).
* Exact Wilcoxon signed-rank on condition means for the 3 QSVC pairs, Holm per task;
  effects: matched-pairs rank-biserial, median difference, Hodges-Lehmann + exact 95 % CI.
* Bayesian signed-rank (Benavoli et al., 2017) QSVC vs. each model, ROPE +-0.005/0.01/0.02,
  prior strength 0.5 (baycomp default) and 1.0.

Secondary: Nemenyi + critical difference (descriptive), paired TOST (annex), McNemar exact
+ Holm per (task, repetition), paired bootstrap of the macro-F1 difference + Holm per
(task, repetition), interaction (exploratory: two-way ANOVA on per-repetition gaps for the
binary task, Spearman/Kendall on condition means).

Outputs: results/estadistica_*.csv. Model names appear in every row.
"""

from __future__ import annotations

import itertools
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats as sps

from risqit_exp.config import Config, expand_grid
from risqit_exp.export import RESULT
from risqit_exp.harness import unit_dir

MODELS = ("rf", "xgb", "qsvc", "svm")
DISPLAY = {
    "rf": "Random Forest",
    "xgb": "XGBoost",
    "qsvc": "QSVC (simulado)",
    "svm": "SVM clásico (control)",
}
FOCUS = "qsvc"
PAIRS = (("qsvc", "rf"), ("qsvc", "xgb"), ("qsvc", "svm"))
ALPHA = 0.05
ROPES = (0.005, 0.01, 0.02)
PRIORS = (0.5, 1.0)
# Studentized range / sqrt(2) for Nemenyi at alpha = 0.05 (Demsar, 2006, table 5a).
Q_ALPHA_005 = {2: 1.960, 3: 2.343, 4: 2.569, 5: 2.728}
BOOTSTRAP_B = 9999
BOOTSTRAP_CHUNK = 500
SEED = 42


def pair_label(a: str, b: str) -> str:
    return f"{DISPLAY[a]} − {DISPLAY[b]}"


# ---------------------------------------------------------------- loading


def load_results(cfg: Config, runs_dir: Path | None = None, conditions=None) -> pd.DataFrame:
    """One row per (condition, repetition, model) with test metrics, timing and convergence."""
    runs_dir = Path(runs_dir) if runs_dir else cfg.path("runs_dir")
    reps = int(cfg["execution"]["repetitions"])
    rows = []
    for cond in expand_grid(cfg) if conditions is None else conditions:
        for r in range(reps):
            udir = runs_dir / unit_dir(cfg, cond, r).relative_to(cfg.path("runs_dir"))
            for key in MODELS:
                path = udir / key / RESULT
                if not path.exists():
                    continue
                rec = json.loads(path.read_text())
                m = rec["test"]["metrics"]
                t = rec["timing"]
                row = {
                    "tarea": cond.task,
                    "condicion": cond.id,
                    "n": cond.size,
                    "proporcion_ataque": cond.attack_proportion,
                    "repeticion": r,
                    "clave": key,
                    "modelo": DISPLAY[key],
                    "f1_macro": m["f1_macro"],
                    "accuracy": m["accuracy"],
                    "precision_macro": m["precision_macro"],
                    "recall_macro": m["recall_macro"],
                    "busqueda_cv_s": t["cv_search_s"],
                    "entrenamiento_final_s": t["train_s"] + (t.get("train_kernel_s") or 0.0),
                    "inferencia_ms_por_flujo": t["inference_per_sample_ms"],
                    "convergencia_fraccion": rec["convergence"].get("fraction_mean"),
                    "flag_no_convergio": rec["flags"].get("flag_no_convergio"),
                    "pred_path": str(udir / key / "test_predictions.parquet"),
                }
                if cond.task == "binary":
                    row["recall_ataque"] = m["per_class"]["Ataque"]["recall"]
                    row["f1_ataque"] = m["per_class"]["Ataque"]["f1"]
                    row["average_precision"] = (
                        rec["test"].get("pr_curve", {}).get("average_precision")
                    )
                    for fam, v in rec["test"].get("recall_by_family", {}).items():
                        if "recall" in v:
                            row[f"recall_{fam}"] = v["recall"]
                else:
                    attack = [c for c in m["per_class"] if c != "Benigno"]
                    row["recall_ataque"] = float(
                        np.mean([m["per_class"][c]["recall"] for c in attack])
                    )
                    row["f1_ataque"] = float(np.mean([m["per_class"][c]["f1"] for c in attack]))
                rows.append(row)
    return pd.DataFrame(rows)


def condition_means(df: pd.DataFrame, metric: str = "f1_macro") -> pd.DataFrame:
    """Matrix condition x model of the mean over repetitions (columns in MODELS order)."""
    wide = df.pivot_table(index="condicion", columns="clave", values=metric, aggfunc="mean")
    return wide[[k for k in MODELS if k in wide.columns]]


# ---------------------------------------------------------------- Friedman / Nemenyi


def friedman(matrix: pd.DataFrame) -> dict:
    """Friedman chi2 and Iman-Davenport F on an N x k matrix (higher = better)."""
    x = matrix.to_numpy(float)
    n, k = x.shape
    chi2, p = sps.friedmanchisquare(*x.T)
    ranks = sps.rankdata(-x, axis=1).mean(axis=0)  # rank 1 = best
    ff = (n - 1) * chi2 / (n * (k - 1) - chi2) if n * (k - 1) != chi2 else np.inf
    df1, df2 = k - 1, (k - 1) * (n - 1)
    p_id = float(sps.f.sf(ff, df1, df2)) if np.isfinite(ff) else 0.0
    cd = Q_ALPHA_005[k] * np.sqrt(k * (k + 1) / (6.0 * n))
    return {
        "N": n,
        "k": k,
        "chi2": float(chi2),
        "p_friedman": float(p),
        "F_iman_davenport": float(ff),
        "gl1": df1,
        "gl2": df2,
        "p_iman_davenport": p_id,
        "diferencia_critica": float(cd),
        "rangos": dict(zip(matrix.columns, ranks.tolist(), strict=True)),
    }


def nemenyi(matrix: pd.DataFrame) -> pd.DataFrame:
    import scikit_posthocs as sp

    p = sp.posthoc_nemenyi_friedman(matrix.to_numpy(float))
    p.index = p.columns = list(matrix.columns)
    return p


# ---------------------------------------------------------------- Wilcoxon exact


def _signed_ranks(d: np.ndarray, zero_method: str) -> tuple[np.ndarray, np.ndarray]:
    """Return (ranks, signs) used by the statistic; zero differences handled per method."""
    d = np.asarray(d, float)
    if zero_method == "pratt":
        r = sps.rankdata(np.abs(d))
        keep = d != 0
        return r[keep], np.sign(d[keep])
    # zsplit: zeros are ranked and their rank split between T+ and T- (sign 0 -> half)
    r = sps.rankdata(np.abs(d))
    return r, np.sign(d)


def _signrank_null(ranks: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Exact null distribution of T+ = sum of ranks with random signs, by dynamic
    programming on doubled ranks (midranks are multiples of 0.5). Returns (values, probs)."""
    r2 = np.rint(np.asarray(ranks, float) * 2).astype(np.int64)
    dist = np.zeros(int(r2.sum()) + 1)
    dist[0] = 1.0
    for r in r2:
        shifted = np.zeros_like(dist)
        shifted[r:] = dist[: len(dist) - r]
        dist = 0.5 * (dist + shifted)
    return np.arange(len(dist)) / 2.0, dist


def wilcoxon_exact(d, zero_method: str = "zsplit") -> dict:
    """Exact two-sided signed-rank test (exact null by convolution).

    Handles ties (midranks) and zeros (zsplit or pratt) exactly.
    """
    ranks, signs = _signed_ranks(d, zero_method)
    nz = signs != 0
    fixed = 0.5 * ranks[~nz].sum()  # zsplit: half of each zero rank in T+
    t_plus = float(ranks[signs > 0].sum() + fixed)
    t_minus = float(ranks[signs < 0].sum() + fixed)
    r_nz = ranks[nz]
    if len(r_nz) == 0:
        return {"T_mas": t_plus, "T_menos": t_minus, "p": 1.0, "ceros": int((~nz).sum())}
    values, probs = _signrank_null(r_nz)
    center = r_nz.sum() / 2.0
    obs = abs(t_plus - fixed - center)
    p = float(probs[np.abs(values - center) >= obs - 1e-9].sum())
    return {"T_mas": t_plus, "T_menos": t_minus, "p": min(1.0, p), "ceros": int((~nz).sum())}


def rank_biserial(d) -> float:
    """Matched-pairs rank-biserial (Kerby, 2014), zeros dropped."""
    d = np.asarray(d, float)
    d = d[d != 0]
    if len(d) == 0:
        return 0.0
    r = sps.rankdata(np.abs(d))
    return float((r[d > 0].sum() - r[d < 0].sum()) / r.sum())


def hodges_lehmann(d, alpha: float = ALPHA) -> tuple[float, float, float]:
    """HL estimator (median of Walsh averages) and exact CI from the signed-rank
    distribution without ties (Hollander & Wolfe)."""
    d = np.asarray(d, float)
    n = len(d)
    i, j = np.triu_indices(n)
    walsh = np.sort((d[i] + d[j]) / 2.0)
    hl = float(np.median(walsh))
    # Exact null distribution of T+ for n untied observations.
    _, probs = _signrank_null(np.arange(1, n + 1))
    cdf = np.cumsum(probs[::2])  # integer ranks: T+ takes integer values only
    # largest c with P(T <= c - 1) <= alpha/2 ; CI = [W_(c), W_(M+1-c)] (1-based)
    c = int(np.searchsorted(cdf, alpha / 2.0, side="right"))  # P(T <= c-1) <= a/2
    m = len(walsh)
    if c < 1:
        return hl, float("nan"), float("nan")
    return hl, float(walsh[c - 1]), float(walsh[m - c])


def holm(pvals) -> np.ndarray:
    from statsmodels.stats.multitest import multipletests

    p = np.asarray(pvals, float)
    if len(p) == 0:
        return p
    return multipletests(p, alpha=ALPHA, method="holm")[1]


# ---------------------------------------------------------------- Bayesian signed-rank


def bayesian_signed_rank(
    d, rope: float, prior: float = 0.5, n_samples: int = 50000, seed: int = SEED
) -> dict:
    """Bayesian signed-rank test (Benavoli et al., 2017, JMLR 18(77)), as in baycomp:
    Dirichlet process with a pseudo-observation at 0 of weight `prior`; for each draw of
    weights w, P(left) = sum_ij w_i w_j [z_i + z_j < -2 rope], etc.
    Returns posterior probabilities that A < B (izquierda), equivalent, A > B (derecha),
    where d = A - B."""
    z = np.concatenate([[0.0], np.asarray(d, float)])
    weights = np.concatenate([[prior], np.ones(len(z) - 1)])
    rng = np.random.default_rng(seed)
    s = z[:, None] + z[None, :]
    left_m = (s < -2 * rope).astype(float)
    right_m = (s > 2 * rope).astype(float)
    win = np.zeros(3)
    for start in range(0, n_samples, 10000):
        w = rng.dirichlet(weights, size=min(10000, n_samples - start))
        pl = np.einsum("bi,ij,bj->b", w, left_m, w)
        pr = np.einsum("bi,ij,bj->b", w, right_m, w)
        pe = 1.0 - pl - pr
        idx = np.argmax(np.stack([pl, pe, pr], axis=1), axis=1)
        win += np.bincount(idx, minlength=3)
    win /= n_samples
    return {"p_izquierda": win[0], "p_equivalentes": win[1], "p_derecha": win[2]}


def tost_paired(d, margin: float = 0.01) -> dict:
    """Paired TOST on mean difference (t-based), margin +-margin. Annex only."""
    d = np.asarray(d, float)
    n = len(d)
    mean, se = d.mean(), d.std(ddof=1) / np.sqrt(n)
    if se == 0:
        p = 0.0 if abs(mean) < margin else 1.0
        return {"media": float(mean), "p_tost": p}
    p_low = sps.t.sf((mean + margin) / se, n - 1)
    p_high = sps.t.cdf((mean - margin) / se, n - 1)
    return {"media": float(mean), "p_tost": float(max(p_low, p_high))}


# ---------------------------------------------------------------- per-flow tests


def mcnemar_exact(y_true, pred_a, pred_b) -> dict:
    a_ok, b_ok = pred_a == y_true, pred_b == y_true
    n01 = int(np.sum(a_ok & ~b_ok))  # only A right
    n10 = int(np.sum(~a_ok & b_ok))  # only B right
    n = n01 + n10
    p = 1.0 if n == 0 else float(sps.binomtest(n01, n, 0.5).pvalue)
    return {"solo_a_acierta": n01, "solo_b_acierta": n10, "p": p}


def _f1_macro_from_conf(conf: np.ndarray, k: int) -> np.ndarray:
    """conf: (B, k*k) counts, row-major true x pred -> macro F1 per row (B,)."""
    c = conf.reshape(-1, k, k)
    tp = np.einsum("bii->bi", c)
    pred_tot = c.sum(axis=1)
    true_tot = c.sum(axis=2)
    denom = pred_tot + true_tot
    with np.errstate(divide="ignore", invalid="ignore"):
        f1 = np.where(denom > 0, 2 * tp / denom, 0.0)
    return f1.mean(axis=1)


def bootstrap_f1(
    y_true: np.ndarray,
    preds: dict[str, np.ndarray],
    classes: list[str],
    b: int = BOOTSTRAP_B,
    seed: int = SEED,
) -> dict[str, np.ndarray]:
    """Bootstrap distribution of macro F1 for several prediction vectors over the SAME
    resampled test flows (paired). Returns {name: array (B,)}."""
    k = len(classes)
    idx = {c: i for i, c in enumerate(classes)}
    yt = np.array([idx[v] for v in y_true])
    onehots = {}
    for name, p in preds.items():
        cell = yt * k + np.array([idx[v] for v in p])
        oh = np.zeros((len(yt), k * k), np.float32)
        oh[np.arange(len(yt)), cell] = 1.0
        onehots[name] = oh
    n = len(yt)
    rng = np.random.default_rng(seed)
    out = {name: np.empty(b) for name in preds}
    for start in range(0, b, BOOTSTRAP_CHUNK):
        size = min(BOOTSTRAP_CHUNK, b - start)
        draws = rng.integers(0, n, size=(size, n)) + (np.arange(size) * n)[:, None]
        counts = np.bincount(draws.ravel(), minlength=size * n).reshape(size, n)
        counts = counts.astype(np.float32)
        for name, oh in onehots.items():
            out[name][start : start + size] = _f1_macro_from_conf(counts @ oh, k)
    return out


def bootstrap_p(observed: float, boot_diff: np.ndarray) -> tuple[float, float, float]:
    """Two-sided p of H0: diff = 0 from the centered bootstrap distribution, and the
    95 % percentile CI."""
    centered = boot_diff - boot_diff.mean()
    p = (1 + np.sum(np.abs(centered) >= abs(observed) - 1e-12)) / (len(boot_diff) + 1)
    lo, hi = np.percentile(boot_diff, [2.5, 97.5])
    return float(p), float(lo), float(hi)


# ---------------------------------------------------------------- orchestration


def _f1_from_pred(y_true, pred, classes) -> float:
    k = len(classes)
    idx = {c: i for i, c in enumerate(classes)}
    yt = np.array([idx[v] for v in y_true])
    yp = np.array([idx[v] for v in pred])
    conf = np.bincount(yt * k + yp, minlength=k * k).astype(float)[None, :]
    return float(_f1_macro_from_conf(conf, k)[0])


def _unit_tests(task, cond, r, paths, b):
    from risqit_exp.splits import task_classes

    classes = list(task_classes(task))
    frames = {
        k: pd.read_parquet(paths[k], columns=["flow_id", "y_true", "y_pred"])
        .sort_values("flow_id")
        .reset_index(drop=True)
        for k in MODELS
    }
    y_true = frames[FOCUS]["y_true"].to_numpy(str)
    for k in MODELS:
        if not np.array_equal(frames[k]["flow_id"], frames[FOCUS]["flow_id"]):
            raise ValueError(f"flujos de prueba distintos en {cond} r{r} ({k})")
    preds = {k: frames[k]["y_pred"].to_numpy(str) for k in MODELS}
    boot = bootstrap_f1(y_true, preds, classes, b=b)
    base = {"tarea": task, "condicion": cond, "repeticion": r}
    mc_rows, bs_rows = [], []
    for a, bb in PAIRS:
        lab = {"modelo_a": DISPLAY[a], "modelo_b": DISPLAY[bb], "par": pair_label(a, bb)}
        mc_rows.append({**base, **lab, **mcnemar_exact(y_true, preds[a], preds[bb])})
        obs = _f1_from_pred(y_true, preds[a], classes) - _f1_from_pred(y_true, preds[bb], classes)
        p, lo, hi = bootstrap_p(obs, boot[a] - boot[bb])
        bs_rows.append(
            {**base, **lab, "diferencia_f1": obs, "ic95_inf": lo, "ic95_sup": hi, "p": p, "B": b}
        )
    return mc_rows, bs_rows


def per_flow_tests(
    df: pd.DataFrame, b: int = BOOTSTRAP_B, n_jobs: int = 1
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """McNemar and paired bootstrap per (condition, repetition, QSVC pair).

    The bootstrap resamples the common test set with the same seed in every unit, so
    the two models of a pair always see the same resampled flows (paired)."""
    from joblib import Parallel, delayed

    jobs = []
    for (task, cond, r), g in df.groupby(["tarea", "condicion", "repeticion"], sort=False):
        paths = dict(zip(g["clave"], g["pred_path"], strict=True))
        if all(k in paths for k in MODELS):
            jobs.append(delayed(_unit_tests)(task, cond, r, paths, b))
    results = Parallel(n_jobs=n_jobs)(jobs)
    mc = pd.DataFrame([row for m, _ in results for row in m])
    bs = pd.DataFrame([row for _, s_ in results for row in s_])
    for t in (mc, bs):
        if len(t):
            t["p_holm"] = t.groupby(["tarea", "repeticion"])["p"].transform(holm)
            t["significativo"] = t["p_holm"] < ALPHA
    return mc, bs


def _count_table(t: pd.DataFrame, sign_col: str | None) -> pd.DataFrame:
    """Descriptive: in how many of the repetitions each (condition, pair) is significant."""
    if not len(t):
        return t
    t = t.assign(_fav=(t[sign_col] > 0) & t["significativo"] if sign_col else False)
    g = t.groupby(["tarea", "condicion", "modelo_a", "modelo_b", "par"], sort=False)
    out = g.agg(
        repeticiones=("p", "size"),
        significativas=("significativo", "sum"),
        significativas_a_favor_de_a=("_fav", "sum"),
    )
    if not sign_col:
        out = out.drop(columns="significativas_a_favor_de_a")
    return out.reset_index()


def spearman_exact(x, y, max_exact: int = 9) -> tuple[float, float]:
    """Spearman rho; two-sided p by full permutation for small N (the asymptotic p is
    wrong there: with N = 4 and rho = -1 it gives 0 instead of 2/24)."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    res = sps.spearmanr(x, y)
    if len(x) > max_exact:
        return float(res.statistic), float(res.pvalue)
    rx, ry = sps.rankdata(x), sps.rankdata(y)
    obs = abs(np.corrcoef(rx, ry)[0, 1])
    perms = np.array(list(itertools.permutations(ry)))
    rxc = rx - rx.mean()
    pc = perms - perms.mean(axis=1, keepdims=True)
    r = (pc @ rxc) / (np.linalg.norm(rxc) * np.linalg.norm(pc, axis=1))
    return float(res.statistic), float(np.mean(np.abs(r) >= obs - 1e-12))


def interaction(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Exploratory: two-way ANOVA (binary, per-repetition gaps) and rank correlations."""
    import statsmodels.formula.api as smf
    from statsmodels.stats.anova import anova_lm

    anova_rows, corr_rows = [], []
    wide = df.pivot_table(
        index=["tarea", "condicion", "n", "proporcion_ataque", "repeticion"],
        columns="clave",
        values="f1_macro",
    ).reset_index()
    for a, b in PAIRS:
        wide["brecha"] = wide[a] - wide[b]
        lab = {"modelo_a": DISPLAY[a], "modelo_b": DISPLAY[b], "par": pair_label(a, b)}
        binary = wide[wide["tarea"] == "binary"]
        cell_sizes = binary.groupby(["n", "proporcion_ataque"]).size()
        if (
            binary["n"].nunique() > 1
            and binary["proporcion_ataque"].nunique() > 1
            and len(cell_sizes)
            and cell_sizes.min() >= 2  # a saturated model needs residual df
        ):
            fit = smf.ols("brecha ~ C(n) * C(proporcion_ataque)", data=binary).fit()
            table = anova_lm(fit, typ=2)
            shapiro_p = float(sps.shapiro(fit.resid).pvalue) if len(fit.resid) >= 3 else None
            cells = [g["brecha"].to_numpy() for _, g in binary.groupby(["n", "proporcion_ataque"])]
            levene_p = float(sps.levene(*cells).pvalue) if len(cells) > 1 else None
            for term, row in table.iterrows():
                anova_rows.append(
                    {
                        "tarea": "binary",
                        **lab,
                        "termino": term,
                        "suma_cuadrados": row["sum_sq"],
                        "gl": row["df"],
                        "F": row.get("F"),
                        "p": row.get("PR(>F)"),
                        "shapiro_residuos_p": shapiro_p,
                        "levene_celdas_p": levene_p,
                        "nota": "exploratorio (hipótesis surgida de los datos descriptivos)",
                    }
                )
        means = wide.groupby(["tarea", "condicion", "n", "proporcion_ataque"])["brecha"].mean()
        means = means.reset_index()
        for task, g in means.groupby("tarea"):
            for factor in ("n", "proporcion_ataque"):
                sub = g
                if task == "multiclass":
                    # two axes: volume axis at 0.50; imbalance axis at n = 2000
                    sub = g[g["proporcion_ataque"] == 0.5] if factor == "n" else g[g["n"] == 2000]
                if sub[factor].nunique() < 3:
                    continue
                rho, rho_p = spearman_exact(sub[factor], sub["brecha"])
                tau = sps.kendalltau(sub[factor], sub["brecha"], variant="b")
                corr_rows.append(
                    {
                        "tarea": task,
                        **lab,
                        "factor": factor,
                        "N": len(sub),
                        "spearman_rho": rho,
                        "spearman_p": rho_p,
                        "kendall_tau_b": tau.statistic,
                        "kendall_p": tau.pvalue,
                        "nota": "exploratorio"
                        if task == "binary"
                        else "descriptivo (sin potencia)",
                    }
                )
    return pd.DataFrame(anova_rows), pd.DataFrame(corr_rows)


def rank_tests(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    fried_rows, nem_rows, wil_rows, bay_rows, tost_rows = [], [], [], [], []
    for task, g in df.groupby("tarea", sort=False):
        mat = condition_means(g)
        for label, cols in (("4 modelos", list(MODELS)), ("3 paradigmas", ["rf", "xgb", "qsvc"])):
            sub = mat[cols].dropna()
            if len(sub) < 2:
                continue
            fr = friedman(sub)
            for key, rank in fr.pop("rangos").items():
                fried_rows.append(
                    {
                        "tarea": task,
                        "comparacion": label,
                        "modelo": DISPLAY[key],
                        "rango_medio": rank,
                        **fr,
                    }
                )
            if label == "4 modelos":
                nem = nemenyi(sub)
                for a, b in itertools.combinations(cols, 2):
                    nem_rows.append(
                        {
                            "tarea": task,
                            "modelo_a": DISPLAY[a],
                            "modelo_b": DISPLAY[b],
                            "par": pair_label(a, b),
                            "p_nemenyi": float(nem.loc[a, b]),
                            "diferencia_rangos": fr_rank_diff(sub, a, b),
                            "diferencia_critica": fr["diferencia_critica"],
                            "nota": "descriptivo",
                        }
                    )
        rows = []
        for a, b in PAIRS:
            d = (mat[a] - mat[b]).dropna().to_numpy()
            w = wilcoxon_exact(d, "zsplit")
            w_pratt = wilcoxon_exact(d, "pratt")
            hl, lo, hi = hodges_lehmann(d)
            rows.append(
                {
                    "tarea": task,
                    "modelo_a": DISPLAY[a],
                    "modelo_b": DISPLAY[b],
                    "par": pair_label(a, b),
                    "N": len(d),
                    "T_mas": w["T_mas"],
                    "T_menos": w["T_menos"],
                    "ceros": w["ceros"],
                    "p_exacto": w["p"],
                    "p_exacto_pratt": w_pratt["p"],
                    "rango_biserial": rank_biserial(d),
                    "mediana_diferencia": float(np.median(d)),
                    "hodges_lehmann": hl,
                    "hl_ic95_inf": lo,
                    "hl_ic95_sup": hi,
                    "a_mejor_en": int((d > 0).sum()),
                    "b_mejor_en": int((d < 0).sum()),
                }
            )
            for rope in ROPES:
                for prior in PRIORS:
                    bay_rows.append(
                        {
                            "tarea": task,
                            "modelo_a": DISPLAY[a],
                            "modelo_b": DISPLAY[b],
                            "par": pair_label(a, b),
                            "N": len(d),
                            "rope": rope,
                            "prior": prior,
                            **bayesian_signed_rank(d, rope, prior),
                            "primario": rope == 0.01 and prior == 0.5,
                        }
                    )
            tost_rows.append(
                {
                    "tarea": task,
                    "modelo_a": DISPLAY[a],
                    "modelo_b": DISPLAY[b],
                    "par": pair_label(a, b),
                    "N": len(d),
                    "margen": 0.01,
                    **tost_paired(d),
                    "nota": "anexo (robustez)",
                }
            )
        wt = pd.DataFrame(rows)
        wt["p_holm"] = holm(wt["p_exacto"])
        wt["significativo"] = wt["p_holm"] < ALPHA
        wil_rows.append(wt)
    return {
        "friedman": pd.DataFrame(fried_rows),
        "nemenyi": pd.DataFrame(nem_rows),
        "wilcoxon": pd.concat(wil_rows, ignore_index=True) if wil_rows else pd.DataFrame(),
        "bayes": pd.DataFrame(bay_rows),
        "tost": pd.DataFrame(tost_rows),
    }


def fr_rank_diff(mat: pd.DataFrame, a: str, b: str) -> float:
    ranks = pd.DataFrame(sps.rankdata(-mat.to_numpy(float), axis=1), columns=mat.columns)
    return float(ranks[a].mean() - ranks[b].mean())


def imbalance_tests(cfg: Config, main: pd.DataFrame) -> pd.DataFrame | None:
    """Weighted (runs_balanceado/) vs. unweighted (runs/) per model: paired differences per
    repetition and an exact Wilcoxon on the condition means (low power, N = 6)."""
    from risqit_exp.kernel_ext import imbalance_conditions

    spec = cfg["imbalance_analysis"]
    wdir = cfg.root / spec["runs_dir"]
    if not wdir.exists():
        return None
    conds = imbalance_conditions(cfg)
    weighted = load_results(cfg, wdir, conds)
    if not len(weighted):
        return None
    keys = ["tarea", "condicion", "repeticion", "clave"]
    metrics = ["f1_macro", "recall_ataque", "accuracy"]
    fam = [c for c in weighted.columns if c.startswith("recall_") and c != "recall_ataque"]
    fam = [c for c in fam if c != "recall_macro"]
    merged = weighted[keys + ["modelo", "n", "proporcion_ataque"] + metrics + fam].merge(
        main[keys + metrics + fam], on=keys, suffixes=("_ponderado", "_sin_ponderar")
    )
    for m in metrics + fam:
        merged[f"dif_{m}"] = merged[f"{m}_ponderado"] - merged[f"{m}_sin_ponderar"]
    return merged


def imbalance_wilcoxon(merged: pd.DataFrame) -> pd.DataFrame:
    """Exact Wilcoxon per model over the 6 conditions of the imbalance analysis (both
    tasks pooled, as fixed in the plan: minimum p = 2/2^6), on the condition means of the
    weighted - unweighted difference. Holm across the 4 models, per metric. In the
    multiclass condition, "recall_ataque" is the mean recall of the 6 attack families."""
    rows = []
    for key, g in merged.groupby("clave", sort=False):
        for m in ("f1_macro", "recall_ataque"):
            d = g.groupby("condicion")[f"dif_{m}"].mean().to_numpy()
            w = wilcoxon_exact(d)
            rows.append(
                {
                    "modelo": DISPLAY[key],
                    "metrica": m,
                    "N": len(d),
                    "ponderado_mejor_en": int((d > 0).sum()),
                    "sin_ponderar_mejor_en": int((d < 0).sum()),
                    "mediana_diferencia": float(np.median(d)),
                    "p_exacto": w["p"],
                    "rango_biserial": rank_biserial(d),
                    "nota": f"poca potencia (p mínimo 2/2^{len(d)})",
                }
            )
    out = pd.DataFrame(rows)
    if len(out):
        out["p_holm"] = out.groupby("metrica")["p_exacto"].transform(holm)
    return out


def run_stats(cfg: Config, bootstrap_b: int = BOOTSTRAP_B, n_jobs: int | None = None) -> dict:
    out_dir = cfg.path("results_dir")
    df = load_results(cfg)
    complete = df.groupby(["condicion", "repeticion"])["clave"].nunique()
    incomplete = complete[complete < len(MODELS)]
    if len(incomplete):
        raise RuntimeError(f"unidades incompletas: {list(incomplete.index)[:5]}…")
    tables = rank_tests(df)
    n_jobs = int(cfg["execution"]["n_jobs"]) if n_jobs is None else n_jobs
    mc, bs = per_flow_tests(df, b=bootstrap_b, n_jobs=n_jobs)
    tables["mcnemar"] = mc
    diff = mc["solo_a_acierta"] - mc["solo_b_acierta"] if len(mc) else None
    tables["mcnemar_recuento"] = _count_table(mc.assign(_d=diff), "_d") if len(mc) else mc
    tables["bootstrap_f1"] = bs
    tables["bootstrap_f1_recuento"] = _count_table(bs, "diferencia_f1")
    anova, corr = interaction(df)
    tables["interaccion_anova"] = anova
    tables["interaccion_correlaciones"] = corr
    merged = imbalance_tests(cfg, df)
    if merged is not None:
        tables["desbalance_pares"] = merged
        tables["desbalance_wilcoxon"] = imbalance_wilcoxon(merged)
    written = []
    for name, t in tables.items():
        path = out_dir / f"estadistica_{name}.csv"
        t.to_csv(path, index=False)
        written.append(path.name)
    return {"tablas": written, "unidades": int(len(complete)), "desbalance": merged is not None}
