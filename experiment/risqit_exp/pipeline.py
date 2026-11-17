"""Task 1.7: common preprocessing pipeline shared by RF, XGBoost and QSVC.

(float64 cast) -> StandardScaler -> PCA(8) -> MinMaxScaler(0, pi). It is always fitted on
the training fold only and then applied (transform, never refit) to validation or test.
"""

from __future__ import annotations

import math

import numpy as np
from sklearn.decomposition import PCA
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, MinMaxScaler, StandardScaler

from risqit_exp.config import Config


def build_pipeline(
    n_components: int = 8, feature_range=(0.0, math.pi), seed: int = 42, clip: bool = True
) -> Pipeline:
    # clip=True (decided 17/11): rows unseen at fit time can land far outside [0, pi] in
    # small conditions, which blows up the ZZ feature map's (pi - x_i)(pi - x_j) angles.
    # The same pipeline (and clipping) is used by all three models; the clipped share is
    # measured with clipping_stats() and recorded.
    # Stored features are float32; computing in float64 keeps PCA precise and the output
    # inside [0, pi] (pi rounded to float32 is slightly above pi). np.asarray keeps the
    # serialized artifact free of any dependency on this package.
    to_float64 = FunctionTransformer(np.asarray, kw_args={"dtype": np.float64}, validate=False)
    return Pipeline(
        [
            ("float64", to_float64),
            ("scaler", StandardScaler()),
            ("pca", PCA(n_components=n_components, svd_solver="full", random_state=seed)),
            ("minmax", MinMaxScaler(feature_range=tuple(feature_range), clip=clip)),
        ]
    )


def pipeline_from_config(cfg: Config) -> Pipeline:
    p = cfg["pipeline"]
    return build_pipeline(
        int(p["pca_components"]), tuple(p["minmax_range"]), cfg.seed, bool(p.get("clip", True))
    )


def fit_transform_fold(
    pipeline: Pipeline, x_train: np.ndarray, x_other: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Fit on the training fold only; transform the other split with the fitted state."""
    z_train = pipeline.fit_transform(x_train)
    return z_train, pipeline.transform(x_other)


# Values beyond the range by less than this are floating-point noise at the training
# extremes (1 ulp past 0 or pi), not genuine clipping.
CLIP_TOLERANCE = 1e-9


def clipping_stats(pipeline: Pipeline, x: np.ndarray) -> dict[str, float | int]:
    """Share of output values that fall outside the MinMax range *before* clipping.

    Recomputes the MinMax step without clipping (z * scale_ + min_) from the fitted state;
    the pipeline itself is not modified.
    """
    pre = pipeline[:-1].transform(x)
    minmax = pipeline.named_steps["minmax"]
    raw = pre * minmax.scale_ + minmax.min_
    lo, hi = minmax.feature_range
    below = int((raw < lo - CLIP_TOLERANCE).sum())
    above = int((raw > hi + CLIP_TOLERANCE).sum())
    total = int(raw.size)
    return {
        "values": total,
        "below": below,
        "above": above,
        "clipped": below + above,
        "clipped_pct": 100.0 * (below + above) / total if total else 0.0,
    }
