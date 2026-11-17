"""Model registry: the three compared paradigms plus the classical SVM control."""

from risqit_exp.models import qsvc, rf, svm, xgb

MODELS = {m.KEY: m for m in (rf, xgb, qsvc, svm)}
COMPARED = ("rf", "xgb", "qsvc")  # the three paradigms under comparison
CONTROLS = ("svm",)  # "SVM clásico (control)"
