"""Resumable grid harness (task 2.5).

Work unit = (condition, repetition). Units run in parallel processes (n_jobs, default 4),
largest conditions first; every model inside a unit trains single-threaded. A model counts
as done when its result.json exists (and, for repetition 0, its app artifact too), so:
  * re-running skips finished models and retries failed or missing ones;
  * a failing model is logged in runs/<condition>/r<r>/errors/<model>.json and the
    other models and units continue.
"""

from __future__ import annotations

import json
import logging
import time
import traceback
from datetime import datetime
from pathlib import Path

from joblib import Parallel, delayed

from risqit_exp.config import Condition, Config
from risqit_exp.data import condition_data, feature_names, load_pool, load_test
from risqit_exp.export import (
    MANIFEST,
    RESULT,
    write_artifact,
    write_json_atomic,
    write_run,
)
from risqit_exp.run import ALL_MODELS, build_context, run_baselines, run_model
from risqit_exp.runtime import limit_threads
from risqit_exp.splits import generate_splits, unit_id

log = logging.getLogger("risqit.harness")
BASELINES = "baselines.json"
UNIT = "unit.json"


def unit_dir(cfg: Config, cond: Condition, r: int) -> Path:
    return cfg.path("runs_dir") / cond.id / f"r{r}"


def exports_artifacts(cfg: Config) -> bool:
    return bool(cfg["execution"].get("export_artifacts", True))


def model_complete(cfg: Config, cond: Condition, r: int, key: str) -> bool:
    """Done = result.json exists (and, for r = 0 when exporting, the artifact it names).

    The artifact is looked up by the version_id stored in the record itself, not recomputed
    from the current config: changing one model's grid must not send the other models back
    to training. Stale results are retired explicitly by archiving them (see docs/PLAN.md).
    """
    result = unit_dir(cfg, cond, r) / key / RESULT
    if not result.exists():
        return False
    if r == 0 and exports_artifacts(cfg):
        vid = json.loads(result.read_text())["version_id"]
        return (cfg.path("artifacts_dir") / vid / MANIFEST).exists()
    return True


def pending(cfg: Config, cond: Condition, r: int, keys) -> tuple[list[str], bool]:
    models = [k for k in keys if not model_complete(cfg, cond, r, k)]
    baselines = not (unit_dir(cfg, cond, r) / BASELINES).exists()
    return models, baselines


def _provenance(cfg: Config) -> dict:
    fp = json.loads((cfg.path("processed_dir") / "fingerprints.json").read_text())
    return {
        "schema_sha256": fp["schema_sha256"],
        "pool_content_sha256": fp["pool"]["content_sha256"],
        "test_content_sha256": fp["test"]["content_sha256"],
    }


def _partition(entry: dict) -> dict:
    keys = ("seed", "sample_sha256", "folds_sha256", "file_sha256", "class_counts", "family_quotas")
    return {k: entry[k] for k in keys}


def execute_unit(
    cfg: Config, data, r: int, partition: dict, provenance: dict, keys: list[str], baselines: bool
) -> dict:
    """Runs in a worker process. Never raises: failures are recorded and reported."""
    limit_threads(int(cfg["execution"]["threads_per_model"]))
    cond = data.condition
    udir = unit_dir(cfg, cond, r)
    t0 = time.perf_counter()
    status: dict[str, str] = {}

    def record_error(key: str, exc: BaseException) -> None:
        write_json_atomic(
            udir / "errors" / f"{key}.json",
            {
                "model": key,
                "error": repr(exc),
                "traceback": traceback.format_exc(),
                "at": datetime.now().isoformat(timespec="seconds"),
            },
        )
        status[key] = "fallido"

    try:
        ctx = build_context(cfg, data, r, partition, provenance)
    except Exception as exc:  # the whole unit cannot run
        for key in keys:
            record_error(key, exc)
        return {"unit": unit_id(cond, r), "models": status, "seconds": time.perf_counter() - t0}

    for key in keys:
        try:
            record, predictions, model_obj = run_model(ctx, key)
            if r == 0 and exports_artifacts(cfg):
                write_artifact(cfg.path("artifacts_dir"), record, predictions, model_obj)
            write_run(udir / key, record, predictions)
            (udir / "errors" / f"{key}.json").unlink(missing_ok=True)
            status[key] = "ok"
        except Exception as exc:
            record_error(key, exc)
    if baselines:
        try:
            write_json_atomic(udir / BASELINES, run_baselines(ctx))
            status["baselines"] = "ok"
        except Exception as exc:
            record_error("baselines", exc)
    summary = {"unit": unit_id(cond, r), "models": status, "seconds": time.perf_counter() - t0}
    previous = json.loads((udir / UNIT).read_text()) if (udir / UNIT).exists() else {}
    write_json_atomic(
        udir / UNIT,
        {
            **previous,
            **summary,
            "status": "ejecutada",
            "models": {**previous.get("models", {}), **status},
        },
    )
    return summary


def run_grid(
    cfg: Config,
    conditions: list[Condition],
    repetitions: int,
    keys=ALL_MODELS,
    n_jobs: int | None = None,
    echo=print,
    baselines: bool = True,
) -> dict:
    keys = list(keys)
    n_jobs = int(cfg["execution"]["n_jobs"]) if n_jobs is None else n_jobs
    runs = cfg.path("runs_dir")
    runs.mkdir(parents=True, exist_ok=True)
    logfile = runs / "harness.log"

    def note(msg: str) -> None:
        line = f"{datetime.now().isoformat(timespec='seconds')} {msg}"
        echo(line)
        with open(logfile, "a") as fh:
            fh.write(line + "\n")

    # Splits: create any missing unit (cheap, deterministic).
    index_path = cfg.path("processed_dir") / "splits" / "index.json"
    units_index = json.loads(index_path.read_text())["units"] if index_path.exists() else {}
    missing = [
        c for c in conditions if any(unit_id(c, r) not in units_index for r in range(repetitions))
    ]
    if missing:
        units_index = generate_splits(cfg, conditions=missing, repetitions=repetitions)["units"]

    provenance = _provenance(cfg)
    todo, skipped, inviable = [], [], []
    for cond in conditions:
        for r in range(repetitions):
            entry = units_index[unit_id(cond, r)]
            if entry["status"] != "ok":
                write_json_atomic(
                    unit_dir(cfg, cond, r) / UNIT,
                    {"unit": unit_id(cond, r), "status": "inviable", "reason": entry["reason"]},
                )
                inviable.append(unit_id(cond, r))
                continue
            models, need_baselines = pending(cfg, cond, r, keys)
            need_baselines = need_baselines and baselines
            if not models and not need_baselines:
                skipped.append(unit_id(cond, r))
                continue
            todo.append((cond, r, entry, models, need_baselines))
    todo.sort(key=lambda u: (-u[0].size, u[0].task, u[0].attack_proportion, u[1]))
    note(
        f"grilla: {len(todo)} unidades por correr, {len(skipped)} ya hechas, "
        f"{len(inviable)} inviables; n_jobs={n_jobs}; modelos={','.join(keys)}; "
        f"repeticiones=0..{repetitions - 1}"
    )
    if inviable:
        note(f"ATENCIÓN: unidades inviables: {', '.join(inviable)}")

    results = []
    if todo:
        feats = feature_names(cfg)
        pool, test = load_pool(cfg, feats), load_test(cfg, feats)
        jobs = (
            delayed(execute_unit)(
                cfg,
                condition_data(cfg, cond, pool, test, feats, repetition=r),
                r,
                _partition(entry),
                provenance,
                models,
                baselines,
            )
            for cond, r, entry, models, baselines in todo
        )
        parallel = Parallel(n_jobs=n_jobs, backend="loky", return_as="generator_unordered")
        for i, res in enumerate(parallel(jobs), 1):
            failed = [k for k, v in res["models"].items() if v != "ok"]
            note(
                f"[{i}/{len(todo)}] {res['unit']} {res['seconds']:.0f} s"
                + (f" — FALLIDOS: {', '.join(failed)}" if failed else "")
            )
            results.append(res)
    failed = {r["unit"]: [k for k, v in r["models"].items() if v != "ok"] for r in results}
    failed = {u: ks for u, ks in failed.items() if ks}
    summary = {"ran": len(results), "skipped": len(skipped), "inviable": inviable, "failed": failed}
    note(f"fin: {summary['ran']} corridas, {len(failed)} con fallas, {len(skipped)} salteadas")
    return summary
