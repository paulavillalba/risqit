"""Synthetic artifacts in the exact format of the experimental module ("risqit-model/1" joblib,
manifest, test_predictions.parquet) and synthetic results/ summaries.

Everything here is SYNTHETIC test data: tiny models trained on random numbers. Every manifest
carries "synthetic": true and no figure is a real experimental result.
"""

import csv
import json
import math
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.decomposition import PCA
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import confusion_matrix, f1_score, precision_recall_fscore_support
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import LabelEncoder, MinMaxScaler, StandardScaler
from sklearn.svm import SVC
from xgboost import XGBClassifier

from app.registry.inference import predict, quantum_kernel
from app.registry.manifest import file_sha256

FEATURES = [f"atributo_sintetico_{i}" for i in range(6)]
FAMILIES = ["DoS", "DDoS", "PortScan", "FuerzaBruta", "Web", "Botnet"]
DISPLAY = {
    "rf": "Random Forest",
    "xgb": "XGBoost",
    "qsvc": "QSVC (simulado)",
    "svm": "SVM clásico (control)",
}
SCORE = {
    "rf": "Probabilidad (no calibrada)",
    "xgb": "Probabilidad (no calibrada)",
    "qsvc": "Margen de decisión",
    "svm": "Margen de decisión",
}
N_TEST = 40
# Conditions with artifacts: the two initial active ones plus one more per task.
CONDITIONS = [
    ("binary", 4000, 0.20),
    ("binary", 250, 0.05),
    ("multiclass", 4000, 0.50),
    ("multiclass", 2000, 0.50),
]


def _data(task: str, n: int, seed: int):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=(n, len(FEATURES)))
    family = np.array(["Benigno"] * n, dtype=object)
    attack = x[:, 0] + 0.3 * x[:, 1] > 0.2
    family[attack] = np.array(FAMILIES)[np.abs(x[attack, 2] * 3).astype(int) % 6]
    y = np.where(attack, "Ataque", "Benigno") if task == "binary" else family
    return x, y.astype(str), family.astype(str)


def _pipeline(x) -> Pipeline:
    return Pipeline(
        [
            ("scale", StandardScaler()),
            ("pca", PCA(n_components=2, random_state=42)),
            ("minmax", MinMaxScaler(feature_range=(0.0, math.pi), clip=True)),
        ]
    ).fit(x)


def _model(algorithm: str, z, y):
    if algorithm == "rf":
        return {
            "estimator": RandomForestClassifier(n_estimators=10, random_state=42, n_jobs=1).fit(
                z, y
            )
        }
    if algorithm == "xgb":
        enc = LabelEncoder().fit(y)
        est = XGBClassifier(
            n_estimators=10, max_depth=3, n_jobs=1, tree_method="hist", device="cpu"
        ).fit(z, enc.transform(y))
        return {"estimator": est, "label_encoder": enc}
    if algorithm == "qsvc":
        payload = {
            "z_train": np.asarray(z, dtype=np.float64),
            "bandwidth": 1.0,
            "feature_map": {
                "function": "zz_feature_map",
                "num_qubits": 2,
                "reps": 1,
                "entanglement": "linear",
            },
        }
        k = quantum_kernel(payload, z)
        payload["svc"] = SVC(kernel="precomputed", C=10, decision_function_shape="ovr").fit(k, y)
        payload["classes"] = [str(c) for c in payload["svc"].classes_]
        return payload
    return {"estimator": SVC(kernel="rbf", C=10, decision_function_shape="ovr").fit(z, y)}


def _metrics(y_true, y_pred, labels) -> dict:
    p, r, f, s = precision_recall_fscore_support(y_true, y_pred, labels=labels, zero_division=0)
    out = {"accuracy": float(np.mean(y_true == y_pred)), "n": len(y_true)}
    for avg in ("macro", "micro"):
        pa, ra, fa, _ = precision_recall_fscore_support(
            y_true, y_pred, labels=labels, average=avg, zero_division=0
        )
        out |= {f"precision_{avg}": pa, f"recall_{avg}": ra, f"f1_{avg}": fa}
    out["per_class"] = {
        c: {"precision": p[i], "recall": r[i], "f1": f[i], "support": int(s[i])}
        for i, c in enumerate(labels)
    }
    out["confusion_matrix"] = {
        "labels": labels,
        "matrix": confusion_matrix(y_true, y_pred, labels=labels).tolist(),
    }
    return out


def synthetic_test_set(task: str):
    """The synthetic common test set: flow ids 1..N_TEST."""
    x, y, family = _data(task, N_TEST, seed=7)
    return np.arange(1, N_TEST + 1), x, y, family


def make_artifact(root: Path, algorithm: str, task: str, size: int, prop: float) -> str:
    cond = f"{task}_n{size:04d}_p{int(round(prop * 100)):02d}"
    version = f"{algorithm}-{cond}-synthetic"
    x, y, _ = _data(task, 120, seed=size + int(prop * 100))
    pipe = _pipeline(x)
    labels = ["Benigno", "Ataque"] if task == "binary" else ["Benigno", *FAMILIES]
    obj = {
        "format": "risqit-model/1",
        "algorithm": algorithm,
        "task": task,
        "classes": labels,
        "features": FEATURES,
        "pipeline": pipe,
        "model": _model(algorithm, pipe.transform(x), y),
    }
    ids, xt, yt, ft = synthetic_test_set(task)
    out = predict(obj, xt)
    folder = root / version
    folder.mkdir(parents=True)
    joblib.dump(obj, folder / "model.joblib")
    pd.DataFrame(
        {"flow_id": ids, "family": ft, "y_true": yt, "y_pred": out.predicted, "score": out.score}
    ).to_parquet(folder / "test_predictions.parquet", index=False)
    metrics = _metrics(yt, np.array(out.predicted), labels)
    f1 = float(f1_score(yt, out.predicted, labels=labels, average="macro", zero_division=0))
    summary = {
        k: {"mean": float(metrics[k]), "std": 0.01}
        for k in metrics
        if k.endswith(("macro", "micro")) or k == "accuracy"
    }
    summary["per_class"] = {
        c: {k: {"mean": float(v), "std": 0.01} for k, v in vals.items() if k != "support"}
        for c, vals in metrics["per_class"].items()
    }
    importance = None
    if algorithm in ("rf", "xgb"):
        importance = {
            "method": "permutation",
            "scoring": "f1_macro",
            "n_repeats": 5,
            "sample_size": N_TEST,
            "seconds": 0.1,
            "features": [
                {"name": f, "mean": 0.1 * (i + 1), "std": 0.01} for i, f in enumerate(FEATURES)
            ],
        }
    manifest = {
        "synthetic": True,
        "format": "risqit-run/1",
        "version_id": version,
        "algorithm": algorithm,
        "display_name": DISPLAY[algorithm],
        "role": "control" if algorithm == "svm" else "compared",
        "score_label": SCORE[algorithm],
        "task": task,
        "condition": {"id": cond, "size": size, "attack_proportion": prop},
        "repetition": 0,
        "data": {"features": FEATURES, **TESTSET_HASHES},
        "hyperparameters": {"synthetic": True},
        "cv": {"summary": summary, "folds": [{}] * 5},
        "test": {"metrics": metrics | {"f1_macro": f1}},
        "timing": {
            "cv_search_s": 1.0,
            "cv_kernel_s": None,
            "train_s": 0.5,
            "train_kernel_s": None,
            "inference_per_sample_ms": 0.01,
        },
        "importance": importance,
        "convergence": {},
        "flags": {},
        "clipping": {},
        "artifact": {
            "model_joblib_sha256": file_sha256(folder / "model.joblib"),
            "test_predictions_sha256": file_sha256(folder / "test_predictions.parquet"),
        },
    }
    (folder / "manifest.json").write_text(json.dumps(manifest, default=float), encoding="utf-8")
    return version


def make_results(root: Path) -> None:
    """Synthetic results/resumen_grilla_*.csv with one row per (condition, model)."""
    root.mkdir(parents=True, exist_ok=True)
    rows = [
        (task, f"{task}_n{n:04d}_p{int(round(p * 100)):02d}", n, p, DISPLAY[a])
        for task, n, p in CONDITIONS
        for a in DISPLAY
    ]
    with (root / "resumen_grilla_f1.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                "tarea",
                "condicion",
                "n",
                "proporcion_ataque",
                "modelo",
                "f1_macro_mean",
                "f1_macro_std",
                "repeticiones",
            ]
        )
        w.writerows([*r, 0.5, 0.05, 5] for r in rows)
    with (root / "resumen_grilla_tiempos.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        cols = ["busqueda_cv_s", "entrenamiento_final_s", "inferencia_ms_por_flujo"]
        w.writerow(
            [
                "tarea",
                "condicion",
                "n",
                "proporcion_ataque",
                "modelo",
                *[f"{c}_{s}" for c in cols for s in ("mean", "std")],
                "repeticiones",
            ]
        )
        w.writerows([*r, 2.0, 0.1, 1.0, 0.1, 0.02, 0.001, 5] for r in rows)


TESTSET_HASHES: dict[str, str] = {}


def make_testset(root: Path) -> Path:
    """Synthetic data/processed/{test.parquet, schema.json}: the 40 synthetic test flows with
    their attributes, and the fingerprints the manifests carry (contract 2.4.0)."""
    from app.registry.testset import frame_fingerprint

    folder = root / "testset"
    folder.mkdir(parents=True, exist_ok=True)
    ids, x, _, family = synthetic_test_set("multiclass")
    frame = pd.DataFrame({"flow_id": ids.astype("int64"), "family": family})
    for i, name in enumerate(FEATURES):
        frame[name] = x[:, i].astype("float32")
    frame.to_parquet(folder / "test.parquet", index=False)
    schema = {
        "synthetic": True,
        "n_features": len(FEATURES),
        "features": [
            {"position": i, "name": n, "dtype": "float32"} for i, n in enumerate(FEATURES)
        ],
    }
    (folder / "schema.json").write_text(json.dumps(schema), encoding="utf-8")
    TESTSET_HASHES.update(
        schema_sha256=file_sha256(folder / "schema.json"),
        test_content_sha256=frame_fingerprint(pd.read_parquet(folder / "test.parquet")),
    )
    return folder


def build(root: Path) -> tuple[Path, Path]:
    artifacts, results = root / "artifacts", root / "results"
    make_testset(root)
    for task, size, prop in CONDITIONS:
        for algorithm in DISPLAY:
            make_artifact(artifacts, algorithm, task, size, prop)
    make_results(results)
    return artifacts, results
