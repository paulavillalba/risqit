"""Exports for chapter 7 (task 3.3): CSV + PNG at 300 dpi, Spanish labels, decimal comma.

Reads only stored results (runs/, the original-grid archive, runs_balanceado/ and the
results/estadistica_*.csv written by `stats`). Every figure is written next to the CSV
it was drawn from (same stem). Presentation figures (16:9, large type, fewer elements)
go to results/figuras_presentacion/.

CSVs keep the dot as decimal separator (machine-readable, like the other results/ CSVs);
the comma is used in every number drawn on a figure.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

from risqit_exp.config import Config, expand_grid  # noqa: E402
from risqit_exp.harness import unit_dir  # noqa: E402
from risqit_exp.stats import DISPLAY, MODELS, PAIRS, load_results, pair_label  # noqa: E402

DPI = 300
# Categorical slots 1-4 of the reference palette (validated: adjacent CVD dE >= 9.1).
# Aqua and yellow sit below 3:1 on white, so every line also has a marker shape and
# a legend/direct label (secondary encoding).
COLORS = {"rf": "#2a78d6", "xgb": "#eb6834", "qsvc": "#1baf7a", "svm": "#eda100"}
MARKERS = {"rf": "o", "xgb": "s", "qsvc": "^", "svm": "D"}
MUTED = "#898781"
INK = "#0b0b0b"
INK2 = "#52514e"
GRID = "#e1e0d9"
AXIS = "#c3c2b7"
NEUTRAL = "#f0efec"
SEQ = LinearSegmentedColormap.from_list(
    "azul", ["#cde2fb", "#86b6ef", "#3987e5", "#256abf", "#184f95", "#0d366b"]
)
DIV = LinearSegmentedColormap.from_list(
    "rojo_azul", ["#a52a2a", "#e34948", "#f2a3a2", NEUTRAL, "#9ec5f4", "#3987e5", "#184f95"]
)
TASK_NAME = {"binary": "Binaria", "multiclass": "Multiclase"}
BASELINES = {"most_frequent": "Dummy (most_frequent)", "stratified": "Dummy (stratified)"}
FAMILIES = ("DoS", "DDoS", "PortScan", "FuerzaBruta", "Web", "Botnet")
FAMILY_NAME = {"FuerzaBruta": "Fuerza bruta"}


# ---------------------------------------------------------------- style helpers


def _num(v: float, dec: int | None = None) -> str:
    s = f"{v:.{dec}f}" if dec is not None else f"{v:g}"
    if s.startswith("-") and float(s) == 0:
        s = s[1:]  # no "-0,000"
    return s.replace(".", ",").replace("-", "−")


def _sig(v: float) -> str:
    """Two significant figures below 10, integers above (for log-scale bar labels)."""
    return _num(round(v)) if v >= 10 else _num(float(f"{v:.2g}"))


def _p(v: float) -> str:
    return "p < 0,0001" if v < 1e-4 else f"p = {_num(v, 4)}"


def _comma(ax, axes: str = "xy") -> None:
    fmt = FuncFormatter(lambda v, _: _num(round(v, 6)))
    if "x" in axes:
        ax.xaxis.set_major_formatter(fmt)
    if "y" in axes:
        ax.yaxis.set_major_formatter(fmt)


def _style(ax, grid_axis: str = "y") -> None:
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(AXIS)
    ax.tick_params(colors=INK2, labelsize=plt.rcParams["xtick.labelsize"], length=3, color=AXIS)
    ax.tick_params(which="minor", length=0)
    ax.xaxis.label.set_color(INK2)
    ax.yaxis.label.set_color(INK2)
    ax.title.set_color(INK)
    if grid_axis:
        ax.grid(axis=grid_axis, color=GRID, linewidth=0.6)
        ax.set_axisbelow(True)


def _rc(presentation: bool = False) -> None:
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 13 if presentation else 9,
            "axes.titlesize": 15 if presentation else 9.5,
            "axes.labelsize": 13 if presentation else 9,
            "legend.fontsize": 12 if presentation else 8,
            "xtick.labelsize": 12 if presentation else 8,
            "ytick.labelsize": 12 if presentation else 8,
            "legend.frameon": False,
            "axes.titleweight": "bold",
            "axes.titlelocation": "left",
            "figure.facecolor": "white",
            "savefig.facecolor": "white",
        }
    )


def _read(path: Path) -> pd.DataFrame | None:
    """A results CSV, or None if it is missing or has no rows (e.g. Friedman with N = 1)."""
    if not path.exists() or path.stat().st_size == 0:
        return None
    try:
        df = pd.read_csv(path)
    except pd.errors.EmptyDataError:
        return None
    return df if len(df) else None


def _save(fig, path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=DPI, bbox_inches="tight")
    plt.close(fig)
    return path.name


def _model_lines(ax, data: pd.DataFrame, x: str, keys=MODELS, lw: float = 2.0, ms: float = 5):
    """One line per model: mean over repetitions with +-1 sample std error bars."""
    for key in keys:
        g = data[data["clave"] == key].groupby(x)["valor"].agg(["mean", "std"]).reset_index()
        if not len(g):
            continue
        ax.errorbar(
            g[x],
            g["mean"],
            yerr=g["std"],
            color=COLORS[key],
            marker=MARKERS[key],
            markersize=ms,
            linewidth=lw,
            capsize=2.5,
            elinewidth=1,
            label=DISPLAY[key],
            markeredgecolor="white",
            markeredgewidth=0.8,
        )


# ---------------------------------------------------------------- data


def _baselines(cfg: Config) -> pd.DataFrame:
    rows = []
    for cond in expand_grid(cfg):
        for r in range(int(cfg["execution"]["repetitions"])):
            path = unit_dir(cfg, cond, r) / "baselines.json"
            if not path.exists():
                continue
            b = json.loads(path.read_text())["baselines"]
            for name, label in BASELINES.items():
                m = b[name]["metrics"]
                rows.append(
                    {
                        "tarea": cond.task,
                        "condicion": cond.id,
                        "n": cond.size,
                        "proporcion_ataque": cond.attack_proportion,
                        "repeticion": r,
                        "clave": name,
                        "modelo": label,
                        "f1_macro": m["f1_macro"],
                        "accuracy": m["accuracy"],
                        "precision_macro": m["precision_macro"],
                        "recall_macro": m["recall_macro"],
                    }
                )
    return pd.DataFrame(rows)


def performance_table(df: pd.DataFrame, base: pd.DataFrame) -> pd.DataFrame:
    """7.2: mean +- sample std over repetitions per condition and model (with baselines)."""
    metrics = ["f1_macro", "accuracy", "precision_macro", "recall_macro"]
    both = pd.concat([df, base], ignore_index=True)
    order = {k: i for i, k in enumerate([*MODELS, *BASELINES])}
    keys = ["tarea", "condicion", "n", "proporcion_ataque", "clave", "modelo"]
    agg = both.groupby(keys)[metrics].agg(["mean", "std"])
    agg.columns = [f"{m}_{s}" for m, s in agg.columns]
    agg["repeticiones"] = both.groupby(keys)["repeticion"].nunique()
    out = agg.reset_index()
    out["_o"] = out["clave"].map(order)
    return out.sort_values(["tarea", "n", "proporcion_ataque", "_o"]).drop(columns=["_o", "clave"])


# ---------------------------------------------------------------- chapter 7 figures


def fig_volume(df: pd.DataFrame, out: Path) -> list[str]:
    data = df[df["proporcion_ataque"] == 0.5].assign(valor=df["f1_macro"])
    csv = data.groupby(["tarea", "n", "modelo"])["valor"].agg(["mean", "std"]).reset_index()
    csv.columns = ["tarea", "n", "modelo", "f1_macro_media", "f1_macro_desvio"]
    csv.to_csv(out / "fig_7_3_volumen.csv", index=False)
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.0), sharey=False)
    for ax, task in zip(axes, ("binary", "multiclass"), strict=True):
        _model_lines(ax, data[data["tarea"] == task], "n")
        ax.set_xscale("log")
        ax.set_xticks([250, 500, 1000, 2000, 4000])
        ax.set_xticklabels(["250", "500", "1000", "2000", "4000"])
        ax.minorticks_off()
        ax.set_title(f"{TASK_NAME[task]} (50 % de ataque)")
        ax.set_xlabel("Tamaño de la submuestra de entrenamiento (flujos)")
        ax.set_ylabel("F1 macro en la prueba")
        _style(ax)
        _comma(ax, "y")
    axes[1].legend(loc="lower right")
    fig.tight_layout()
    return [_save(fig, out / "fig_7_3_volumen.png")]


def fig_imbalance(df: pd.DataFrame, out: Path) -> list[str]:
    data = df[df["n"] == 2000]
    rows = []
    fig, axes = plt.subplots(2, 2, figsize=(7.2, 5.4))
    for col, task in enumerate(("binary", "multiclass")):
        for row, (metric, label) in enumerate(
            (("f1_macro", "F1 macro"), ("recall_ataque", "Recall de ataque"))
        ):
            d = data[data["tarea"] == task].assign(valor=lambda x, m=metric: x[m])
            agg = d.groupby(["proporcion_ataque", "modelo"])["valor"].agg(["mean", "std"])
            rows.append(agg.reset_index().assign(tarea=task, metrica=metric))
            ax = axes[row, col]
            _model_lines(ax, d, "proporcion_ataque")
            ax.set_xticks([0.05, 0.1, 0.2, 0.5])
            ax.set_xticklabels(["5 %", "10 %", "20 %", "50 %"])
            ax.set_title(f"{TASK_NAME[task]}, n = 2000: {label.lower()}")
            ax.set_xlabel("Proporción de ataque en el entrenamiento")
            ax.set_ylabel(label + (" (macro por familia)" if task == "multiclass" and row else ""))
            _style(ax)
            _comma(ax, "y")
    axes[0, 1].legend(loc="lower right")
    fig.tight_layout()
    pd.concat(rows).rename(columns={"mean": "media", "std": "desvio"}).to_csv(
        out / "fig_7_4_desbalance.csv", index=False
    )
    return [_save(fig, out / "fig_7_4_desbalance.png")]


def _heat(ax, mat: pd.DataFrame, cmap, vmin, vmax, dec=3, signed=False, ylabel=True):
    im = ax.imshow(mat.to_numpy(float), cmap=cmap, vmin=vmin, vmax=vmax, aspect="auto")
    ax.set_xticks(range(mat.shape[1]))
    ax.set_xticklabels([f"{int(round(p * 100))} %" for p in mat.columns])
    ax.set_yticks(range(mat.shape[0]))
    ax.set_yticklabels([str(n) for n in mat.index])
    ax.set_xlabel("Proporción de ataque")
    if ylabel:
        ax.set_ylabel("Tamaño (flujos)")
    for (i, j), v in np.ndenumerate(mat.to_numpy(float)):
        if np.isnan(v):
            continue
        frac = (v - vmin) / (vmax - vmin) if vmax > vmin else 0.5
        dark = frac > 0.6 if not signed else abs(frac - 0.5) > 0.32
        txt = ("+" if signed and round(v, dec) > 0 else "") + _num(v, dec)
        ax.text(j, i, txt, ha="center", va="center", fontsize=6.5, color="white" if dark else INK)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.tick_params(length=0, labelsize=7.5, colors=INK2)
    return im


def fig_heatmap(df: pd.DataFrame, out: Path) -> list[str]:
    b = df[df["tarea"] == "binary"]
    agg = (
        b.groupby(["modelo", "clave", "n", "proporcion_ataque"])["f1_macro"]
        .agg(["mean", "std"])
        .reset_index()
    )
    agg.rename(columns={"mean": "f1_macro_media", "std": "f1_macro_desvio"}).drop(
        columns="clave"
    ).to_csv(out / "fig_7_4_mapa_calor_f1.csv", index=False)
    vmin, vmax = float(agg["mean"].min()), float(agg["mean"].max())
    fig, axes = plt.subplots(2, 2, figsize=(7.2, 6.0))
    for i, (ax, key) in enumerate(zip(axes.ravel(), MODELS, strict=True)):
        mat = agg[agg["clave"] == key].pivot(index="n", columns="proporcion_ataque", values="mean")
        im = _heat(ax, mat, SEQ, vmin, vmax, ylabel=i % 2 == 0)
        ax.set_title(DISPLAY[key])
    cb = fig.colorbar(im, ax=axes, shrink=0.7, label="F1 macro en la prueba (media de 5 rep.)")
    cb.ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: _num(round(v, 3))))
    cb.outline.set_visible(False)
    return [_save(fig, out / "fig_7_4_mapa_calor_f1.png")]


def fig_family_recall(df: pd.DataFrame, out: Path) -> list[str]:
    b = df[df["tarea"] == "binary"]
    cols = [f"recall_{f}" for f in FAMILIES if f"recall_{f}" in b.columns]
    long = b.melt(
        id_vars=["condicion", "n", "proporcion_ataque", "repeticion", "clave", "modelo"],
        value_vars=cols,
        var_name="familia",
        value_name="recall",
    )
    long["familia"] = long["familia"].str.removeprefix("recall_")
    detail = (
        long.groupby(["condicion", "n", "proporcion_ataque", "modelo", "familia"])["recall"]
        .agg(["mean", "std"])
        .reset_index()
    )
    detail.rename(columns={"mean": "recall_media", "std": "recall_desvio"}).to_csv(
        out / "fig_7_4_recall_familia.csv", index=False
    )
    fig, axes = plt.subplots(1, 2, figsize=(7.4, 3.0), sharey=True)
    for ax, prop in zip(axes, (0.5, 0.05), strict=True):
        sub = long[long["proporcion_ataque"] == prop]
        if not len(sub):
            ax.axis("off")
            continue
        mat = sub.groupby(["clave", "familia"])["recall"].mean().unstack()
        mat = mat.loc[list(MODELS), [f for f in FAMILIES if f in mat.columns]]
        im = ax.imshow(mat.to_numpy(float), cmap=SEQ, vmin=0, vmax=1, aspect="auto")
        for (i, j), v in np.ndenumerate(mat.to_numpy(float)):
            ax.text(
                j,
                i,
                _num(v, 2),
                ha="center",
                va="center",
                fontsize=7,
                color="white" if v > 0.6 else INK,
            )
        ax.set_xticks(range(mat.shape[1]))
        ax.set_xticklabels([FAMILY_NAME.get(f, f) for f in mat.columns], rotation=30, ha="right")
        ax.set_yticks(range(len(MODELS)))
        ax.set_yticklabels([DISPLAY[k] for k in MODELS])
        ax.set_title(f"{int(prop * 100)} % de ataque")
        for s in ax.spines.values():
            s.set_visible(False)
        ax.tick_params(length=0, colors=INK2)
    fig.suptitle(
        "Binaria: recall por familia de ataque (media de los 5 tamaños y las 5 repeticiones)",
        x=0.01,
        ha="left",
        fontsize=9.5,
        fontweight="bold",
        y=1.04,
    )
    cb = fig.colorbar(im, ax=axes, shrink=0.85, label="Recall")
    cb.ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: _num(round(v, 2))))
    cb.outline.set_visible(False)
    return [_save(fig, out / "fig_7_4_recall_familia.png")]


def _gaps(df: pd.DataFrame) -> pd.DataFrame:
    wide = df.pivot_table(
        index=["tarea", "condicion", "n", "proporcion_ataque", "repeticion"],
        columns="clave",
        values="f1_macro",
    ).reset_index()
    rows = []
    for a, b in PAIRS:
        g = wide[["tarea", "condicion", "n", "proporcion_ataque", "repeticion"]].copy()
        g["modelo_a"], g["modelo_b"], g["par"] = DISPLAY[a], DISPLAY[b], pair_label(a, b)
        g["clave_b"] = b
        g["brecha"] = wide[a] - wide[b]
        rows.append(g)
    return pd.concat(rows, ignore_index=True)


def fig_gaps(df: pd.DataFrame, out: Path) -> list[str]:
    gaps = _gaps(df)
    agg = (
        gaps.groupby(
            [
                "tarea",
                "condicion",
                "n",
                "proporcion_ataque",
                "modelo_a",
                "modelo_b",
                "par",
                "clave_b",
            ]
        )["brecha"]
        .agg(["mean", "std"])
        .reset_index()
    )
    agg.rename(columns={"mean": "brecha_media", "std": "brecha_desvio"}).drop(
        columns="clave_b"
    ).to_csv(out / "fig_brechas.csv", index=False)
    names = []
    b = agg[agg["tarea"] == "binary"]
    lim = float(np.nanmax(np.abs(b["mean"]))) if len(b) else 0.1
    fig, axes = plt.subplots(1, 3, figsize=(10.0, 3.3))
    for i, (ax, (_, key)) in enumerate(zip(axes, PAIRS, strict=True)):
        mat = b[b["clave_b"] == key].pivot(index="n", columns="proporcion_ataque", values="mean")
        im = _heat(ax, mat, DIV, -lim, lim, signed=True, ylabel=i == 0)
        ax.set_title(f"QSVC − {DISPLAY[key]}", fontsize=8.5)
    cb = fig.colorbar(
        im, ax=axes, shrink=0.85, label="Brecha de F1 macro\n(azul: QSVC mejor · rojo: QSVC peor)"
    )
    cb.ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: _num(round(v, 3))))
    cb.outline.set_visible(False)
    names.append(_save(fig, out / "fig_brechas_binaria.png"))

    m = gaps[gaps["tarea"] == "multiclass"]
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.0), sharey=True)
    for ax, (axis_name, sel, x) in zip(
        axes,
        (
            ("volumen (50 % de ataque)", m["proporcion_ataque"] == 0.5, "n"),
            ("desbalance (n = 2000)", m["n"] == 2000, "proporcion_ataque"),
        ),
        strict=True,
    ):
        d = m[sel].rename(columns={"brecha": "valor"})
        for _, key in PAIRS:
            g = d[d["clave_b"] == key].groupby(x)["valor"].agg(["mean", "std"]).reset_index()
            ax.errorbar(
                g[x],
                g["mean"],
                yerr=g["std"],
                color=COLORS[key],
                marker=MARKERS[key],
                markersize=5,
                linewidth=2,
                capsize=2.5,
                elinewidth=1,
                label=f"QSVC − {DISPLAY[key]}",
                markeredgecolor="white",
            )
        ax.axhline(0, color=AXIS, linewidth=1)
        if x == "n":
            ax.set_xscale("log")
            ax.set_xticks([250, 500, 1000, 2000, 4000])
            ax.set_xticklabels(["250", "500", "1000", "2000", "4000"])
            ax.minorticks_off()
            ax.set_xlabel("Tamaño (flujos)")
        else:
            ax.set_xticks([0.05, 0.1, 0.2, 0.5])
            ax.set_xticklabels(["5 %", "10 %", "20 %", "50 %"])
            ax.set_xlabel("Proporción de ataque")
        ax.set_title(f"Multiclase, eje {axis_name}")
        ax.set_ylabel("Brecha de F1 macro")
        _style(ax)
        _comma(ax, "y")
    axes[1].legend(loc="best", fontsize=7)
    fig.tight_layout()
    names.append(_save(fig, out / "fig_brechas_multiclase.png"))
    return names


def cost_table(df: pd.DataFrame) -> pd.DataFrame:
    d = df.assign(segundos=df["busqueda_cv_s"] + df["entrenamiento_final_s"])
    g = (
        d.groupby(["tarea", "clave", "modelo"])
        .agg(
            horas_nucleo=("segundos", lambda s: s.sum() / 3600.0),
            unidades=("segundos", "size"),
            inferencia_ms_por_flujo_media=("inferencia_ms_por_flujo", "mean"),
            inferencia_ms_por_flujo_desvio=("inferencia_ms_por_flujo", "std"),
            convergencia_fraccion_media=("convergencia_fraccion", "mean"),
            convergencia_fraccion_max=("convergencia_fraccion", "max"),
            sin_convergencia=("flag_no_convergio", "sum"),
        )
        .reset_index()
    )
    total = g.groupby("tarea")["horas_nucleo"].transform("sum")
    g["participacion_horas"] = g["horas_nucleo"] / total
    g["_o"] = g["clave"].map({k: i for i, k in enumerate(MODELS)})
    return g.sort_values(["tarea", "_o"]).drop(columns=["_o", "clave"])


def fig_cost(df: pd.DataFrame, out: Path) -> list[str]:
    cost = cost_table(df)
    cost.to_csv(out / "fig_7_5_costo.csv", index=False)
    conv = df[
        [
            "tarea",
            "condicion",
            "repeticion",
            "modelo",
            "clave",
            "convergencia_fraccion",
            "flag_no_convergio",
        ]
    ]
    conv.drop(columns="clave").to_csv(out / "fig_7_5_convergencia.csv", index=False)
    names = []
    fig, axes = plt.subplots(1, 2, figsize=(7.4, 3.0))
    width = 0.38
    for i, task in enumerate(("binary", "multiclass")):
        c = cost[cost["tarea"] == task].set_index("modelo")
        for ax, col in zip(axes, ("horas_nucleo", "inferencia_ms_por_flujo_media"), strict=True):
            vals = [c.loc[DISPLAY[k], col] for k in MODELS]
            xs = np.arange(len(MODELS)) + (i - 0.5) * width
            bars = ax.bar(
                xs,
                vals,
                width=width - 0.04,
                color=[COLORS[k] for k in MODELS],
                alpha=1.0 if i == 0 else 0.55,
                edgecolor="white",
                linewidth=1,
            )
            for bar, v in zip(bars, vals, strict=True):
                ax.text(
                    bar.get_x() + bar.get_width() / 2,
                    v * 1.15,
                    _sig(v),
                    ha="center",
                    va="bottom",
                    fontsize=6,
                    color=INK2,
                )
    for ax, ylabel, title in zip(
        axes,
        ("Horas-núcleo (búsqueda CV + ajuste final)", "Inferencia (ms por flujo)"),
        ("Costo de entrenamiento, total de la grilla", "Costo de inferencia, media por unidad"),
        strict=True,
    ):
        ax.set_yscale("log")
        ax.set_xticks(range(len(MODELS)))
        ax.set_xticklabels([DISPLAY[k].replace(" (", "\n(") for k in MODELS], fontsize=7)
        ax.set_ylabel(ylabel)
        ax.set_title(title)
        _style(ax)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: _num(v)))
    fig.tight_layout()
    fig.text(
        0.01,
        -0.02,
        "En cada modelo: barra izquierda = binaria; barra derecha (clara) = multiclase.",
        fontsize=7,
        color=INK2,
    )
    names.append(_save(fig, out / "fig_7_5_costo.png"))

    fig, ax = plt.subplots(figsize=(7.2, 2.8))
    rng = np.random.default_rng(42)
    for i, key in enumerate(MODELS):
        v = df.loc[df["clave"] == key, "convergencia_fraccion"].dropna().to_numpy(float)
        if not len(v):
            continue
        ax.scatter(
            v,
            i + rng.uniform(-0.18, 0.18, len(v)),
            s=10,
            color=COLORS[key],
            alpha=0.7,
            linewidths=0,
        )
        ax.plot([np.median(v)] * 2, [i - 0.3, i + 0.3], color=INK, linewidth=1.5)
    ax.set_yticks(range(len(MODELS)))
    ax.set_yticklabels([DISPLAY[k] for k in MODELS])
    ax.set_xscale("log")
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: _num(v)))
    ax.set_xlabel("Convergencia como fracción del máximo (escala log; línea = mediana)")
    ax.set_title("Convergencia por unidad (todas las condiciones y repeticiones)")
    _style(ax, "x")
    fig.tight_layout()
    names.append(_save(fig, out / "fig_7_5_convergencia.png"))
    return names


def fig_pr(cfg: Config, df: pd.DataFrame, out: Path) -> list[str]:
    """Binary PR curves of repetition 0, largest size, one panel per attack proportion."""
    b = df[(df["tarea"] == "binary") & (df["repeticion"] == 0)]
    b[["condicion", "n", "proporcion_ataque", "modelo", "average_precision"]].to_csv(
        out / "fig_7_2_curvas_pr.csv", index=False
    )
    n_max = int(b["n"].max())
    props = sorted(b["proporcion_ataque"].unique(), reverse=True)
    fig, axes = plt.subplots(1, len(props), figsize=(2.2 * len(props), 2.6), sharey=True)
    axes = np.atleast_1d(axes)
    for ax, prop in zip(axes, props, strict=True):
        cond = b[(b["n"] == n_max) & (b["proporcion_ataque"] == prop)]
        for key in MODELS:
            row = cond[cond["clave"] == key]
            if not len(row):
                continue
            rec = json.loads((Path(row["pred_path"].iloc[0]).parent / "result.json").read_text())
            pr = rec["test"]["pr_curve"]
            ax.step(
                pr["recall"],
                pr["precision"],
                where="post",
                color=COLORS[key],
                linewidth=1.5,
                label=f"{DISPLAY[key]} (AP {_num(pr['average_precision'], 3)})",
            )
        ax.set_title(f"n = {n_max}, {int(round(prop * 100))} % de ataque", fontsize=8)
        ax.set_xlabel("Recall")
        ax.set_xlim(0, 1.01)
        ax.set_ylim(0, 1.02)
        _style(ax, "both")
        _comma(ax)
        ax.legend(fontsize=5.5, loc="lower left")
    axes[0].set_ylabel("Precisión")
    fig.tight_layout()
    return [_save(fig, out / "fig_7_2_curvas_pr.png")]


def fig_reference(cfg: Config, df: pd.DataFrame, out: Path) -> list[str]:
    path = cfg.path("results_dir") / "referencia_pool_completo.csv"
    if not path.exists():
        return []
    ref = pd.read_csv(path)
    best = df.groupby(["tarea", "condicion", "modelo"])["f1_macro"].mean().reset_index()
    best = best.loc[best.groupby(["tarea", "modelo"])["f1_macro"].idxmax()]
    rows = [
        {
            "tarea": r.tarea,
            "modelo": r.modelo,
            "fuente": "Referencia (pool completo, 68 atributos)",
            "condicion": "pool completo",
            "f1_macro": r.f1_macro_prueba,
        }
        for r in ref.itertuples()
    ] + [
        {
            "tarea": r.tarea,
            "modelo": r.modelo,
            "fuente": "Mejor condición de la grilla (media)",
            "condicion": r.condicion,
            "f1_macro": r.f1_macro,
        }
        for r in best.itertuples()
    ]
    t = pd.DataFrame(rows)
    t.to_csv(out / "fig_techo_referencia.csv", index=False)
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.8), sharex=True)
    for ax, task in zip(axes, ("binary", "multiclass"), strict=True):
        s = t[t["tarea"] == task]
        labels = []
        for i, key in enumerate(MODELS):
            g = s[(s["modelo"] == DISPLAY[key]) & s["fuente"].str.startswith("Mejor")]
            if len(g):
                v = g["f1_macro"].iloc[0]
                ax.barh(i, v, color=COLORS[key], height=0.6)
                ax.text(v + 0.003, i, _num(v, 4), va="center", fontsize=7, color=INK2)
            labels.append(DISPLAY[key])
        for j, key in enumerate(("rf", "xgb")):
            g = s[(s["modelo"] == DISPLAY[key]) & s["fuente"].str.startswith("Referencia")]
            if len(g):
                v = g["f1_macro"].iloc[0]
                y = len(MODELS) + j
                ax.barh(y, v, color="white", edgecolor=COLORS[key], hatch="////", height=0.6)
                ax.text(v + 0.003, y, _num(v, 4), va="center", fontsize=7, color=INK2)
                labels.append(f"{DISPLAY[key]}, pool completo")
        ax.set_yticks(range(len(labels)))
        ax.set_yticklabels(labels, fontsize=7)
        ax.invert_yaxis()
        lo = max(0.0, float(s["f1_macro"].min()) - 0.05)
        ax.set_xlim(lo, 1.0)
        ax.set_xlabel("F1 macro en la prueba")
        ax.set_title(TASK_NAME[task])
        _style(ax, "x")
        _comma(ax, "x")
    fig.tight_layout()
    return [_save(fig, out / "fig_techo_referencia.png")]


def fig_cd(res: Path, out: Path) -> list[str]:
    fr, nem = _read(res / "estadistica_friedman.csv"), _read(res / "estadistica_nemenyi.csv")
    if fr is None or nem is None:
        return []
    fr = fr[fr["comparacion"] == "4 modelos"]
    fig, axes = plt.subplots(2, 1, figsize=(7.2, 3.6))
    key_of = {v: k for k, v in DISPLAY.items()}
    for ax, task in zip(axes, ("binary", "multiclass"), strict=True):
        s = fr[fr["tarea"] == task].sort_values("rango_medio")
        if not len(s):
            ax.axis("off")
            continue
        cd, n, k = s["diferencia_critica"].iloc[0], int(s["N"].iloc[0]), int(s["k"].iloc[0])
        ax.set_xlim(k + 0.2, 0.8)
        ax.set_ylim(-1.6, 1.2)
        ax.axhline(0, color=AXIS, linewidth=1)
        for r in range(1, k + 1):
            ax.plot([r, r], [-0.05, 0.05], color=AXIS)
            ax.text(r, 0.12, str(r), ha="center", fontsize=7, color=INK2)
        for i, row in enumerate(s.itertuples()):
            key = key_of[row.modelo]
            y = -0.35 - 0.3 * i
            ax.plot(row.rango_medio, 0, marker=MARKERS[key], color=COLORS[key], markersize=7)
            ax.plot([row.rango_medio, row.rango_medio], [0, y], color=AXIS, linewidth=0.8)
            ax.text(
                row.rango_medio - 0.03,
                y,
                f"{row.modelo} ({_num(row.rango_medio, 2)})",
                va="center",
                ha="left" if row.rango_medio < (k + 1) / 2 else "right",
                fontsize=7,
                color=INK,
            )
        ax.plot([1, 1 + cd], [0.65, 0.65], color=INK, linewidth=1.5)
        ax.text(1 + cd / 2, 0.75, f"DC = {_num(cd, 2)}", ha="center", fontsize=7, color=INK)
        # groups not significantly different (Nemenyi, descriptive)
        tn = nem[nem["tarea"] == task]
        ranks = s.set_index("modelo")["rango_medio"]
        y = 0.35
        for a, b in [(a, b) for a in ranks.index for b in ranks.index if ranks[a] < ranks[b]]:
            p = tn[
                ((tn["modelo_a"] == a) & (tn["modelo_b"] == b))
                | ((tn["modelo_a"] == b) & (tn["modelo_b"] == a))
            ]["p_nemenyi"]
            if len(p) and p.iloc[0] >= 0.05 and abs(ranks[a] - ranks[b]) > 0:
                ax.plot(
                    [ranks[a], ranks[b]],
                    [y, y],
                    color=INK2,
                    linewidth=3,
                    alpha=0.5,
                    solid_capstyle="round",
                )
                y += 0.08
        p_id = s["p_iman_davenport"].iloc[0]
        ax.set_title(
            f"{TASK_NAME[task]}: rango medio (1 = mejor), N = {n} condiciones; "
            f"Iman–Davenport {_p(p_id)}",
            fontsize=8,
        )
        ax.axis("off")
    fig.text(
        0.01,
        0.0,
        "Barras grises: pares sin diferencia significativa según Nemenyi "
        "(descriptivo; la inferencia por pares es Wilcoxon + Holm).",
        fontsize=6.5,
        color=INK2,
    )
    fig.tight_layout()
    return [_save(fig, out / "fig_diferencia_critica.png")]


def _bayes_bars(ax, sub: pd.DataFrame, fontsize=7):
    labels = []
    for i, row in enumerate(sub.itertuples()):
        left = 0.0
        for val, color in (
            (row.p_izquierda, "#e34948"),
            (row.p_equivalentes, "#c3c2b7"),
            (row.p_derecha, "#2a78d6"),
        ):
            ax.barh(i, val, left=left, color=color, height=0.62, edgecolor="white", linewidth=1)
            if val >= 0.08:
                ax.text(
                    left + val / 2,
                    i,
                    _num(val, 2),
                    ha="center",
                    va="center",
                    fontsize=fontsize,
                    color="white" if color != "#c3c2b7" else INK,
                )
            left += val
        labels.append(f"{TASK_NAME[row.tarea]}: QSVC vs. {row.modelo_b}")
    ax.set_yticks(range(len(labels)))
    ax.set_yticklabels(labels)
    ax.invert_yaxis()
    ax.set_xlim(0, 1)
    _comma(ax, "x")


def fig_bayes(res: Path, out: Path) -> list[str]:
    bay = _read(res / "estadistica_bayes.csv")
    if bay is None:
        return []
    names = []
    prim = bay[bay["primario"]]
    fig, ax = plt.subplots(figsize=(7.2, 2.8))
    _bayes_bars(ax, prim)
    ax.set_xlabel("Probabilidad posterior (signed-rank bayesiano, ROPE ±0,01, prior 0,5)")
    ax.set_title(
        "Rojo: el otro modelo es mejor · gris: prácticamente equivalentes · azul: QSVC es mejor",
        fontsize=8,
    )
    _style(ax, "")
    fig.tight_layout()
    names.append(_save(fig, out / "fig_equivalencia_bayes.png"))
    sens = bay[bay["prior"] == 0.5]
    fig, axes = plt.subplots(1, len(sens["rope"].unique()), figsize=(10, 2.8), sharey=True)
    for ax, (rope, g) in zip(np.atleast_1d(axes), sens.groupby("rope"), strict=True):
        _bayes_bars(ax, g, fontsize=6)
        ax.set_title(f"ROPE ±{_num(rope)}", fontsize=8)
        _style(ax, "")
    fig.tight_layout()
    names.append(_save(fig, out / "fig_equivalencia_bayes_sensibilidad.png"))
    return names


def fig_extended_grid(cfg: Config, df: pd.DataFrame, out: Path) -> list[str]:
    arch = cfg.path("original_kernel_runs")
    if not arch.exists():
        return []
    orig = load_results(cfg, arch)
    if not len(orig):
        return []
    keys = ["tarea", "condicion", "n", "proporcion_ataque", "repeticion", "clave", "modelo"]
    m = orig[keys + ["f1_macro"]].merge(
        df[keys + ["f1_macro"]], on=keys, suffixes=("_original", "_extendida")
    )
    m["diferencia"] = m["f1_macro_extendida"] - m["f1_macro_original"]
    m.drop(columns="clave").to_csv(out / "fig_grilla_extendida.csv", index=False)
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.4))
    for ax, key in zip(axes, ("qsvc", "svm"), strict=True):
        s = m[m["clave"] == key]
        for task, mk in (("binary", "o"), ("multiclass", "s")):
            t = s[s["tarea"] == task]
            ax.scatter(
                t["f1_macro_original"],
                t["f1_macro_extendida"],
                s=12,
                marker=mk,
                color=COLORS[key],
                alpha=0.75 if task == "binary" else 0.4,
                label=TASK_NAME[task],
                linewidths=0,
            )
        lo = float(min(s["f1_macro_original"].min(), s["f1_macro_extendida"].min())) - 0.02
        ax.plot([lo, 1], [lo, 1], color=AXIS, linewidth=1)
        ax.set_xlim(lo, 1)
        ax.set_ylim(lo, 1)
        up, down = int((s["diferencia"] > 0).sum()), int((s["diferencia"] < 0).sum())
        ax.set_title(
            f"{DISPLAY[key]}: {up} suben, {down} bajan, mediana "
            f"{'+' if s['diferencia'].median() > 0 else ''}"
            f"{_num(s['diferencia'].median(), 3)}",
            fontsize=8,
        )
        ax.set_xlabel("F1 macro en la prueba, grilla original")
        ax.set_ylabel("F1 macro en la prueba, grilla extendida")
        _style(ax, "both")
        _comma(ax)
        ax.legend(loc="lower right")
    fig.tight_layout()
    return [_save(fig, out / "fig_grilla_extendida.png")]


def fig_imbalance_weighted(res: Path, out: Path) -> list[str]:
    d = _read(res / "estadistica_desbalance_pares.csv")
    if d is None:
        return []
    agg = d.groupby(["tarea", "condicion", "n", "clave", "modelo"])[
        ["dif_f1_macro", "dif_recall_ataque"]
    ].agg(["mean", "std"])
    agg.columns = [f"{a}_{b}" for a, b in agg.columns]
    agg = agg.reset_index()
    agg.drop(columns="clave").to_csv(out / "fig_desbalance_ponderado.csv", index=False)
    conds = list(dict.fromkeys(agg.sort_values(["tarea", "n"])["condicion"]))
    fig, axes = plt.subplots(1, 2, figsize=(7.4, 3.2), sharey=True)
    for ax, (metric, label) in zip(
        axes,
        (("dif_f1_macro", "F1 macro"), ("dif_recall_ataque", "Recall de ataque")),
        strict=True,
    ):
        for j, key in enumerate(MODELS):
            s = agg[agg["clave"] == key].set_index("condicion").reindex(conds)
            ys = np.arange(len(conds)) + (j - 1.5) * 0.18
            ax.errorbar(
                s[f"{metric}_mean"],
                ys,
                xerr=s[f"{metric}_std"],
                fmt=MARKERS[key],
                color=COLORS[key],
                markersize=4.5,
                elinewidth=0.8,
                capsize=1.5,
                label=DISPLAY[key],
                markeredgecolor="white",
                markeredgewidth=0.6,
            )
        ax.axvline(0, color=AXIS, linewidth=1)
        ax.set_yticks(range(len(conds)))
        ax.set_yticklabels(
            [c.replace("binary_", "binaria ").replace("multiclass_", "multiclase ") for c in conds],
            fontsize=7,
        )
        ax.set_xlabel(f"Ponderado − sin ponderar: {label}")
        _style(ax, "x")
        _comma(ax, "x")
    axes[0].invert_yaxis()  # shared y: invert once, first condition on top
    fig.suptitle("Pesos balanceados por clase (5 % de ataque)", fontsize=8.5)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=4, fontsize=7)
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    return [_save(fig, out / "fig_desbalance_ponderado.png")]


def inviable_table(cfg: Config, out: Path) -> str:
    path = cfg.path("processed_dir") / "splits" / "index.json"
    units = json.loads(path.read_text())["units"] if path.exists() else {}
    rows = [
        {"unidad": uid, "estado": e["status"], "motivo": e.get("reason", "")}
        for uid, e in units.items()
        if e.get("status") != "ok"
    ]
    pd.DataFrame(rows, columns=["unidad", "estado", "motivo"]).to_csv(
        out / "inviables.csv", index=False
    )
    return "inviables.csv"


# ---------------------------------------------------------------- presentation


def presentation(df: pd.DataFrame, base: pd.DataFrame, res: Path, out: Path) -> list[str]:
    _rc(presentation=True)
    names = []
    # 1. overall F1 per model and task (mean over conditions and repetitions)
    allm = pd.concat([df, base], ignore_index=True)
    order = [*MODELS, *BASELINES]
    fig, axes = plt.subplots(1, 2, figsize=(13.33, 5.6), sharex=True)
    for ax, task in zip(axes, ("binary", "multiclass"), strict=True):
        s = allm[allm["tarea"] == task].groupby("clave")["f1_macro"].mean().reindex(order)
        colors = [COLORS.get(k, MUTED) for k in order]
        labels = [DISPLAY.get(k, BASELINES.get(k)) for k in order]
        ax.barh(range(len(order)), s.to_numpy(), color=colors, height=0.62)
        for i, v in enumerate(s.to_numpy()):
            ax.text(v + 0.01, i, _num(v, 3), va="center", fontsize=13, color=INK)
        ax.set_yticks(range(len(order)))
        ax.set_yticklabels(labels)
        ax.invert_yaxis()
        ax.set_xlim(0, 1.08)
        ax.set_title(f"{TASK_NAME[task]}: F1 macro medio")
        ax.set_xlabel("F1 macro en la prueba (1 = perfecto)")
        _style(ax, "x")
        _comma(ax, "x")
    fig.suptitle(
        "¿Qué tan bien detecta cada modelo? (promedio de todas las condiciones)",
        x=0.01,
        ha="left",
        fontsize=17,
        fontweight="bold",
        color=INK,
    )
    fig.tight_layout()
    names.append(_save(fig, out / "p1_desempeno_general.png"))

    # 2. volume and 3. imbalance, binary task
    for fname, x, sel, title, xlabel in (
        (
            "p2_volumen.png",
            "n",
            df["proporcion_ataque"] == 0.5,
            "Más datos de entrenamiento: todos mejoran",
            "Flujos de entrenamiento",
        ),
        (
            "p3_desbalance.png",
            "proporcion_ataque",
            df["n"] == 2000,
            "Menos ataques en el entrenamiento: todos empeoran",
            "Proporción de ataque",
        ),
    ):
        d = df[sel & (df["tarea"] == "binary")].assign(valor=lambda z: z["f1_macro"])
        fig, ax = plt.subplots(figsize=(13.33, 6.2))
        _model_lines(ax, d, x, lw=3, ms=10)
        if x == "n":
            ax.set_xscale("log")
            ax.set_xticks([250, 500, 1000, 2000, 4000])
            ax.set_xticklabels(["250", "500", "1000", "2000", "4000"])
            ax.minorticks_off()
        else:
            ax.set_xticks([0.05, 0.1, 0.2, 0.5])
            ax.set_xticklabels(["5 %", "10 %", "20 %", "50 %"])
        ax.set_xlabel(xlabel)
        ax.set_ylabel("F1 macro (binaria)")
        ax.set_title(title)
        _style(ax)
        _comma(ax, "y")
        ax.tick_params(labelsize=13)
        ax.legend(loc="lower right", fontsize=13)
        fig.tight_layout()
        names.append(_save(fig, out / fname))

    # 4. cost
    cost = cost_table(df)
    tot = cost.groupby("modelo")[["horas_nucleo"]].sum()
    inf = cost.groupby("modelo")["inferencia_ms_por_flujo_media"].mean()
    fig, axes = plt.subplots(1, 2, figsize=(13.33, 5.6))
    for ax, series, label, title in (
        (axes[0], tot["horas_nucleo"], "Horas-núcleo (escala log)", "Costo de entrenar la grilla"),
        (axes[1], inf, "Milisegundos por flujo (escala log)", "Costo de clasificar un flujo"),
    ):
        vals = [series.get(DISPLAY[k], np.nan) for k in MODELS]
        ax.bar(range(len(MODELS)), vals, color=[COLORS[k] for k in MODELS], width=0.6)
        for i, v in enumerate(vals):
            ax.text(i, v * 1.2, _sig(v), ha="center", fontsize=13, color=INK)
        ax.set_yscale("log")
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: _num(v)))
        ax.set_xticks(range(len(MODELS)))
        ax.set_xticklabels([DISPLAY[k].replace(" (", "\n(") for k in MODELS])
        ax.set_ylabel(label)
        ax.set_title(title)
        _style(ax)
    fig.tight_layout()
    names.append(_save(fig, out / "p4_costo.png"))

    # 5. equivalence
    bay = _read(res / "estadistica_bayes.csv")
    if bay is not None:
        fig, ax = plt.subplots(figsize=(13.33, 5.2))
        _bayes_bars(ax, bay[bay["primario"]], fontsize=13)
        ax.set_xlabel(
            "Probabilidad (rojo: el otro es mejor · gris: equivalentes · azul: QSVC es mejor)"
        )
        ax.set_title("¿El QSVC simulado gana, empata o pierde? (margen ±0,01 de F1)")
        _style(ax, "")
        fig.tight_layout()
        names.append(_save(fig, out / "p5_equivalencia.png"))
    _rc()
    return names


# ---------------------------------------------------------------- entry point


def run_report(cfg: Config) -> dict:
    _rc()
    res = cfg.path("results_dir")
    res.mkdir(parents=True, exist_ok=True)
    df = load_results(cfg)
    base = _baselines(cfg)
    performance_table(df, base).to_csv(res / "tabla_7_2_desempeno.csv", index=False)
    written = ["tabla_7_2_desempeno.csv", inviable_table(cfg, res)]
    for fn in (fig_volume, fig_imbalance, fig_heatmap, fig_family_recall, fig_gaps, fig_cost):
        written += fn(df, res)
    written += fig_pr(cfg, df, res)
    written += fig_reference(cfg, df, res)
    written += fig_cd(res, res)
    written += fig_bayes(res, res)
    written += fig_extended_grid(cfg, df, res)
    written += fig_imbalance_weighted(res, res)
    pres = presentation(df, base, res, res / "figuras_presentacion")
    return {"resultados": written, "presentacion": pres}
