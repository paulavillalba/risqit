"""Thread limits: every model trains single-threaded so timings are comparable (P10).

`limit_threads()` must run before numpy/scipy load their BLAS in a process; it is called
at CLI start-up and again inside each joblib worker.
"""

from __future__ import annotations

import os

THREAD_VARS = (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "NUMEXPR_NUM_THREADS",
)


def limit_threads(n: int = 1) -> None:
    for var in THREAD_VARS:
        os.environ[var] = str(n)
    try:  # BLAS already loaded in this process: limit it at runtime as well
        from threadpoolctl import threadpool_limits

        threadpool_limits(limits=n)
    except ImportError:  # pragma: no cover
        pass
