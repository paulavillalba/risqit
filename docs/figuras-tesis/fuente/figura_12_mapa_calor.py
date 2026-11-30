"""Figure 12: heatmap of macro F1 on the common test set, binary task (mean of 5 repetitions).

Reads only stored results: runs/<condition>/r<k>/<model>/result.json, the main comparison
(the extended kernel grid for QSVC and SVM; RF and XGBoost unchanged). Nothing is retrained.

    uv run --no-project --python 3.12 --with matplotlib --with numpy \
        python docs/figuras-tesis/fuente/figura_12_mapa_calor.py [runs_dir] [out_dir]

Font: Times New Roman if installed; otherwise Tinos (same metrics, OFL) from $FIG_FONTS,
otherwise any serif. The SVG keeps the text as text with "Times New Roman" first.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.colors import to_rgb  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
RUNS = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "runs"
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "docs" / "figuras-tesis"

SIZES = [250, 500, 1000, 2000, 4000]
PROPS = [0.50, 0.20, 0.10, 0.05]
REPS = 5
MODELS = [  # (directory, panel title)
    ("rf", "Random Forest"),
    ("xgb", "XGBoost"),
    ("qsvc", "QSVC (simulado)"),
    ("svm", "SVM clásica (control)"),
]
CMAP = "Blues"  # sequential, single hue: light = low, dark = high
CM = 1 / 2.54

for d in filter(None, [os.environ.get("FIG_FONTS")]):
    for f in Path(d).glob("tinos-*.ttf"):
        font_manager.fontManager.addfont(str(f))
plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["Times New Roman", "Tinos", "Liberation Serif", "DejaVu Serif"],
    "font.size": 9,
    "svg.fonttype": "none",
    "axes.unicode_minus": False,
})


def es(v: float, dec: int = 3) -> str:
    return f"{v:.{dec}f}".replace(".", ",")


def load() -> dict[str, np.ndarray]:
    """mean[model][i_size, j_prop] over the 5 repetitions; fails if any run is missing."""
    out = {}
    for key, _ in MODELS:
        m = np.full((len(SIZES), len(PROPS)), np.nan)
        for i, n in enumerate(SIZES):
            for j, p in enumerate(PROPS):
                cond = f"binary_n{n:04d}_p{round(p * 100):02d}"
                vals = []
                for r in range(REPS):
                    d = json.loads((RUNS / cond / f"r{r}" / key / "result.json").read_text())
                    assert d["task"] == "binary" and d["condition"]["id"] == cond and d["repetition"] == r
                    vals.append(d["test"]["metrics"]["f1_macro"])
                m[i, j] = float(np.mean(vals))
        out[key] = m
    return out


def text_color(rgba) -> str:
    """Black or white, whichever has the higher WCAG contrast ratio on the cell color."""
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in to_rgb(rgba)]
    lum = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    return "white" if (1.05 / (lum + 0.05)) > ((lum + 0.05) / 0.05) else "black"


def main() -> None:
    data = load()
    vmin = min(float(m.min()) for m in data.values())
    vmax = max(float(m.max()) for m in data.values())
    norm = plt.Normalize(vmin, vmax)
    cmap = plt.get_cmap(CMAP)

    fig, axes = plt.subplots(2, 2, figsize=(16 * CM, 13 * CM), layout="constrained")
    for k, (ax, (key, title)) in enumerate(zip(axes.ravel(), MODELS, strict=True)):
        m = data[key]
        im = ax.imshow(m, cmap=cmap, norm=norm, aspect="auto")
        for (i, j), v in np.ndenumerate(m):
            ax.text(j, i, es(v), ha="center", va="center", fontsize=9, color=text_color(cmap(norm(v))))
        ax.set_title(title, fontsize=10)
        ax.set_xticks(range(len(PROPS)), [str(round(p * 100)) for p in PROPS])
        ax.set_yticks(range(len(SIZES)), [f"{n:,}".replace(",", ".") for n in SIZES])
        if k >= 2:
            ax.set_xlabel("Proporción de ataque (%)")
        if k % 2 == 0:
            ax.set_ylabel("Tamaño de la submuestra (registros)")
        ax.tick_params(length=0)
        for s in ax.spines.values():
            s.set_visible(False)
    cb = fig.colorbar(im, ax=axes, shrink=0.85, pad=0.02)
    cb.set_label("F1 macro en la prueba (media de 5 repeticiones)")
    cb.ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: es(v, 2)))
    cb.outline.set_visible(False)

    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / "figura-12-mapa-calor.png", dpi=300)
    fig.savefig(OUT / "figura-12-mapa-calor.svg")

    print(f"fuente usada: {font_manager.findfont(font_manager.FontProperties(family='serif'))}")
    print(f"mín {es(vmin)}  máx {es(vmax)}")
    for key, title in MODELS:
        m = data[key]
        i, j = np.unravel_index(np.argmin(m), m.shape)
        a, b = np.unravel_index(np.argmax(m), m.shape)
        print(f"{title:24s} 250/5 %: {es(m[0, 3])}  4000/20 %: {es(m[4, 1])}  "
              f"mín {es(m[i, j])} ({SIZES[i]}/{round(PROPS[j] * 100)} %)  "
              f"máx {es(m[a, b])} ({SIZES[a]}/{round(PROPS[b] * 100)} %)")


if __name__ == "__main__":
    main()
