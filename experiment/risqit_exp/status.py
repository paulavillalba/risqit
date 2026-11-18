"""`make grid-status`: completed / failed / pending units and an ETA.

ETA = LPT makespan of the pending units over n_jobs workers. Each unit's duration comes
from the scale pilot (results/piloto_escala.csv), multiplied by a calibration factor
(actual / estimated seconds over the units already completed in this grid), which absorbs
the difference between the pilot's parallelism and the grid's. Read-only and cheap.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

from risqit_exp.config import Config, expand_grid
from risqit_exp.harness import BASELINES, UNIT, model_complete, unit_dir
from risqit_exp.pilot import _interp, _model_seconds, lpt_makespan
from risqit_exp.run import ALL_MODELS
from risqit_exp.splits import n_repetitions, unit_id

PID_FILE = "logs/grid.pid"


def _pilot_per_condition(cfg: Config) -> pd.DataFrame | None:
    path = cfg.path("results_dir") / "piloto_escala.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path)
    per_model = _model_seconds(df[df["section"] == "ajuste"])
    return per_model.groupby(["task", "n"], as_index=False)["seconds"].sum()


def estimated_seconds(pilot: pd.DataFrame | None, task: str, n: int) -> float | None:
    if pilot is None:
        return None
    ref = pilot[pilot["task"] == task]
    return _interp(ref["n"].to_numpy(float), ref["seconds"].to_numpy(), n)


def calibration(pairs: list[tuple[float, float]]) -> float:
    """Sum(actual) / sum(estimated) over completed units; 1.0 when nothing is done yet."""
    est = sum(e for _, e in pairs)
    return sum(a for a, _ in pairs) / est if est > 0 else 1.0


def grid_running(root: Path) -> int | None:
    pid_path = root / PID_FILE
    if not pid_path.exists():
        return None
    pid = int(pid_path.read_text().strip() or 0)
    return pid if pid and Path(f"/proc/{pid}").exists() else None


def grid_status(
    cfg: Config,
    conditions=None,
    repetitions: int | None = None,
    keys=ALL_MODELS,
    need_baselines: bool = True,
) -> dict:
    index_path = cfg.path("processed_dir") / "splits" / "index.json"
    index = json.loads(index_path.read_text())["units"] if index_path.exists() else {}
    pilot = _pilot_per_condition(cfg)
    n_jobs = int(cfg["execution"]["n_jobs"])
    done, failed, pending, inviable, pairs = [], [], [], [], []
    conditions = expand_grid(cfg) if conditions is None else conditions
    repetitions = n_repetitions(cfg) if repetitions is None else repetitions
    for cond in conditions:
        for r in range(repetitions):
            uid, udir = unit_id(cond, r), unit_dir(cfg, cond, r)
            if index.get(uid, {}).get("status") == "inviable":
                inviable.append(uid)
                continue
            est = estimated_seconds(pilot, cond.task, cond.size)
            complete = all(model_complete(cfg, cond, r, k) for k in keys) and (
                not need_baselines or (udir / BASELINES).exists()
            )
            errors = sorted(p.stem for p in (udir / "errors").glob("*.json"))
            if complete:
                done.append(uid)
                info = json.loads((udir / UNIT).read_text()) if (udir / UNIT).exists() else {}
                if est and info.get("seconds"):
                    pairs.append((float(info["seconds"]), est))
            elif errors:
                failed.append({"unit": uid, "models": errors})
            else:
                pending.append((uid, est))
    factor = calibration(pairs)
    eta_s = None
    if pilot is not None:
        remaining = [e * factor for _, e in pending if e] + [0.0]
        eta_s = lpt_makespan(remaining, n_jobs)
    return {
        "total": len(done) + len(failed) + len(pending) + len(inviable),
        "done": len(done),
        "failed": failed,
        "pending": len(pending),
        "inviable": inviable,
        "n_jobs": n_jobs,
        "calibration": factor,
        "eta_seconds": eta_s,
        "running_pid": grid_running(cfg.root),
    }


def _proc(pid: int | None) -> str:
    return f"corriendo (pid {pid})" if pid else "no está corriendo"


def format_status(s: dict, now: datetime | None = None) -> str:
    now = now or datetime.now()
    lines = [
        f"Unidades: {s['done']}/{s['total']} completas · {len(s['failed'])} con fallas · "
        f"{s['pending']} pendientes · {len(s['inviable'])} inviables",
        f"Proceso de la grilla: {_proc(s['running_pid'])} · n_jobs={s['n_jobs']}",
    ]
    if s["eta_seconds"] is not None and s["pending"]:
        end = now + timedelta(seconds=s["eta_seconds"])
        lines.append(
            f"ETA: {s['eta_seconds'] / 3600:.1f} h → {end:%d/%m %H:%M} "
            f"(estimación del piloto × calibración {s['calibration']:.2f} según unidades hechas)"
        )
    for f in s["failed"]:
        lines.append(f"  FALLA {f['unit']}: {', '.join(f['models'])}")
    if s["inviable"]:
        lines.append(f"  inviables: {', '.join(s['inviable'])}")
    return "\n".join(lines)


def status_main(cfg: Config) -> int:
    print(format_status(grid_status(cfg)))
    return 0


def imbalance_status_main(cfg: Config) -> int:
    from risqit_exp.kernel_ext import imbalance_conditions, imbalance_config

    sub = imbalance_config(cfg)
    s = grid_status(
        sub,
        imbalance_conditions(cfg),
        int(cfg["imbalance_analysis"]["repetitions"]),
        need_baselines=False,
    )
    print("Análisis complementario de desbalance (runs_balanceado/)")
    print(format_status(s))
    return 0
