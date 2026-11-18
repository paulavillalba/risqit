"""RF, XGBoost, QSVC and SVM control on SYNTHETIC data (tasks 2.1–2.3b)."""

import io
import pickle

import joblib
import numpy as np
import pytest
from sklearn.ensemble import RandomForestClassifier

from risqit_exp.models import MODELS, qsvc, rf, svm, xgb
from risqit_exp.models.common import margin_scores
from tests.model_fixtures import small_config, synthetic_folds

MULTI = ("Benigno", "DoS", "DDoS", "Web")


def roundtrip(obj):
    buf = io.BytesIO()
    joblib.dump(obj, buf)
    buf.seek(0)
    return joblib.load(buf)


@pytest.mark.parametrize("key", ["rf", "xgb", "qsvc", "svm"])
@pytest.mark.parametrize("classes", [("Benigno", "Ataque"), MULTI])
def test_search_fit_predict_roundtrip(key, classes):
    cfg = small_config()
    folds, x, y = synthetic_folds(cfg, classes=classes)
    model = MODELS[key]
    res = model.search(folds, classes, cfg)
    assert len(res.best_fold_preds) == 5 and len(res.table) >= 2
    assert all(set(p) <= set(classes) for p in res.best_fold_preds)
    z = folds[0].pipeline.fit_transform(x)
    final = model.fit_final(z, y, res.best_params, classes, cfg)
    payload = roundtrip(final.payload)  # survives joblib, like the artifact
    assert b"risqit_exp" not in pickle.dumps(payload)  # backend loads it without this package
    pred = model.predict(payload, z[:7])
    assert pred.y_pred.shape == (7,) and set(pred.y_pred) <= set(classes)
    assert pred.score.shape == (7,) and np.isfinite(pred.score).all()
    assert (pred.score_attack is not None) == (len(classes) == 2)
    assert 0 <= res.convergence["fraction_mean"] <= 1


def test_labels_are_registered():
    assert MODELS["svm"].DISPLAY == "SVM clásico (control)"
    assert MODELS["rf"].SCORE_LABEL == MODELS["xgb"].SCORE_LABEL == "Probabilidad (no calibrada)"
    assert MODELS["qsvc"].SCORE_LABEL == MODELS["svm"].SCORE_LABEL == "Margen de decisión"


# ----------------------------------------------------------------------------- RF


def test_convergence_trees_criterion():
    curve = [(25, 0.30), (50, 0.12), (75, 0.104), (100, 0.10), (125, 0.103), (150, 0.10)]
    assert rf.convergence_trees(curve, 0.005) == 75
    assert rf.convergence_trees(curve, 0.0) == 150
    # A late excursion beyond the tolerance (0.008 at 125 trees) pushes convergence past it.
    spiky = [(25, 0.30), (50, 0.12), (75, 0.104), (100, 0.10), (125, 0.108), (150, 0.10)]
    assert rf.convergence_trees(spiky, 0.005) == 150
    assert rf.convergence_trees([(25, 0.2)], 0.005) == 25


def test_warm_start_forest_equals_direct_fit():
    # The claim that lets RF read n_estimators candidates off the warm-start curve.
    cfg = small_config()
    folds, _, _ = synthetic_folds(cfg)
    f = folds[0]
    warm = RandomForestClassifier(n_estimators=25, warm_start=True, random_state=42, n_jobs=1)
    for t in (25, 50, 75, 100):
        warm.set_params(n_estimators=t).fit(f.z_train, f.y_train)
    direct = RandomForestClassifier(n_estimators=100, random_state=42, n_jobs=1).fit(
        f.z_train, f.y_train
    )
    np.testing.assert_array_equal(warm.predict_proba(f.z_val), direct.predict_proba(f.z_val))


def test_rf_curve_reaches_at_least_200_trees():
    cfg = small_config()
    folds, _, _ = synthetic_folds(cfg)
    res = rf.search(folds, ("Benigno", "Ataque"), cfg)
    curve = res.fold_info[0]["error_curve"]
    assert [t for t, _ in curve] == list(range(25, 201, 25))
    assert res.convergence["max"] == 200
    assert all(i["convergence_trees"] % 25 == 0 for i in res.fold_info)


# ----------------------------------------------------------------------------- XGB


def test_xgb_final_rounds_are_mean_best_iteration_plus_one():
    cfg = small_config()
    folds, _, _ = synthetic_folds(cfg, classes=MULTI)
    res = xgb.search(folds, MULTI, cfg)
    its = [i["best_iteration"] for i in res.fold_info]
    assert res.best_params["n_estimators"] == round(np.mean(np.array(its) + 1))
    assert all(0 <= i < 60 for i in its)


def test_xgb_label_encoder_is_persisted_and_decodes_strings():
    cfg = small_config()
    folds, x, y = synthetic_folds(cfg, classes=MULTI)
    z = folds[0].pipeline.fit_transform(x)
    final = xgb.fit_final(
        z, y, {"max_depth": 4, "learning_rate": 0.1, "n_estimators": 20}, MULTI, cfg
    )
    payload = roundtrip(final.payload)
    assert list(payload["label_encoder"].classes_) == sorted(MULTI)
    assert set(xgb.predict(payload, z).y_pred) <= set(MULTI)
    assert payload["estimator"].get_params()["device"] == "cpu"
    assert payload["estimator"].get_params()["n_jobs"] == 1


# ----------------------------------------------------------------------------- QSVC


def test_minimal_qsvc_end_to_end_2_qubits_20_samples():
    cfg = small_config(pca_components=2)
    folds, x, y = synthetic_folds(cfg, n_per_class=10)  # 20 samples
    assert folds[0].z_train.shape[1] == 2
    res = qsvc.search(folds, ("Benigno", "Ataque"), cfg)
    assert res.kernel_s > 0
    assert {"bandwidth", "C"} == set(res.best_params)
    z = folds[0].pipeline.fit_transform(x)
    final = qsvc.fit_final(z, y, res.best_params, ("Benigno", "Ataque"), cfg)
    payload = roundtrip(final.payload)
    assert payload["feature_map"] == {
        "function": "zz_feature_map",
        "num_qubits": 2,
        "reps": 2,
        "entanglement": "linear",
    }
    pred = qsvc.predict(payload, z)
    assert pred.kernel_s > 0 and len(pred.y_pred) == 20
    assert final.kernel_s > 0 and final.info["circuit"]["depth"] > 0


def test_circuit_depth_comes_from_the_circuit_object():
    cfg = small_config(pca_components=8)
    fm = qsvc.feature_map_config(8, cfg)
    _, circuit = qsvc.make_kernel(fm)
    assert qsvc.circuit_info(fm)["depth"] == circuit.depth()


def test_kernel_concentration_flag_forced():
    # bandwidth ~ 0 maps every sample to the same state: off-diagonal values ~ 1, std ~ 0.
    cfg = small_config(pca_components=2)
    folds, x, y = synthetic_folds(cfg, n_per_class=10)
    z = folds[0].pipeline.fit_transform(x)
    flat = qsvc.fit_final(z, y, {"bandwidth": 1e-6, "C": 1.0}, ("Benigno", "Ataque"), cfg)
    assert flat.info["offdiag_std"] < 0.01 and flat.info["flag_kernel_concentrado"] is True
    spread = qsvc.fit_final(z, y, {"bandwidth": 1.0, "C": 1.0}, ("Benigno", "Ataque"), cfg)
    assert spread.info["flag_kernel_concentrado"] is False


def test_svc_non_convergence_flag_when_max_iter_is_hit():
    cfg = small_config(pca_components=2, qsvc={"max_iter": 1})
    folds, _, _ = synthetic_folds(cfg)
    res = svm.search(folds, ("Benigno", "Ataque"), cfg)
    assert res.convergence["flag_no_convergio"] is True
    assert res.convergence["fraction_mean"] == 1.0


# ----------------------------------------------------------------------------- SVM control


def test_svm_control_uses_qsvc_c_grid_same_folds_and_gamma_grid():
    cfg = small_config()
    folds, _, _ = synthetic_folds(cfg)
    res_svm = svm.search(folds, ("Benigno", "Ataque"), cfg)
    res_q = qsvc.search(folds, ("Benigno", "Ataque"), cfg)
    assert {p["params"]["C"] for p in res_svm.table} == {p["params"]["C"] for p in res_q.table}
    assert {p["params"]["gamma"] for p in res_svm.table} == {"scale", 0.1, 1.0, 10.0, 30.0, 100.0}
    assert len(res_svm.table) == 4 * 6  # C {1, 10, 100, 1000} x 6 gamma values
    assert [i["fold"] for i in res_svm.fold_info] == [i["fold"] for i in res_q.fold_info]


# ----------------------------------------------------------------------------- scores


def test_binary_margin_is_oriented_towards_attack():
    decision = np.array([2.0, -1.5])
    # sklearn sorts classes: ["Ataque", "Benigno"]; positive decision -> "Benigno"
    score, attack = margin_scores(decision, ["Ataque", "Benigno"], ["Benigno", "Ataque"])
    np.testing.assert_array_equal(score, [2.0, 1.5])
    np.testing.assert_array_equal(attack, [-2.0, 1.5])


def test_qsvc_search_computes_each_kernel_once_per_fold_and_bandwidth(monkeypatch):
    """The kernel is computed once per (fold, bandwidth) and the SAME matrix serves every C;
    each matrix is bit-identical to one computed independently."""
    cfg = small_config(pca_components=2, qsvc={"bandwidth": [0.5, 1.0], "C": [1, 10, 100]})
    folds, _, _ = synthetic_folds(cfg, n_per_class=10)
    calls, fits = [], []
    real_kernel, real_fit = qsvc.kernel_matrix, qsvc.fit_svc

    def counting_kernel(kernel, x, y=None):
        calls.append(1)
        return real_kernel(kernel, x, y)

    def recording_fit(k, y, max_iter, **params):
        fits.append((k, params["C"]))
        return real_fit(k, y, max_iter, **params)

    monkeypatch.setattr(qsvc, "kernel_matrix", counting_kernel)
    monkeypatch.setattr(qsvc, "fit_svc", recording_fit)
    qsvc.search(folds, ["Benigno", "Ataque"], cfg)

    n_bw, n_c = 2, 3
    assert len(calls) == 2 * n_bw * len(folds)  # train + validation kernel, never per C
    assert len(fits) == n_bw * len(folds) * n_c
    kernel, _ = qsvc.make_kernel(qsvc.feature_map_config(2, cfg))
    for g in range(n_bw * len(folds)):
        group = fits[g * n_c : (g + 1) * n_c]
        assert [c for _, c in group] == [1.0, 10.0, 100.0]
        assert all(k is group[0][0] for k, _ in group)  # same object reused for every C
        bw = [0.5, 1.0][g // len(folds)]
        fold = folds[g % len(folds)]
        fresh, _ = real_kernel(kernel, fold.z_train * bw)
        assert np.array_equal(group[0][0], fresh)  # bit-identical
