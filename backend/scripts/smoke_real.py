"""End-to-end smoke test on the REAL artifacts, against a throwaway database (never the app's).

Run by `make smoke-real`: registers the 112 artifacts, classifies a real test flow and the same
flow pasted as a manual row, runs the quantum worker once, and checks that the worker's QSVC
answer equals the QSVC prediction the experiment stored for that flow. Prints timings.
"""

import base64
import os
import sys
import time
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Model, ModelMetric, Profile, User
from app.db.session import get_engine
from app.main import app
from app.registry.loader import load
from app.security.passwords import hash_password
from app.worker import __main__ as worker
from app.worker.runner import InferenceProcess

ORIGIN = os.environ.get("PUBLIC_ORIGIN", "https://localhost")


def main() -> int:
    command.upgrade(Config("alembic.ini"), "head")
    engine = get_engine()
    with Session(engine) as db:
        pid = db.execute(select(Profile.id).where(Profile.name == "Analista")).scalar_one()
        db.add(
            User(
                username="smoke-analyst",
                password_hash=hash_password("smoke test passphrase"),
                profile_id=pid,
            )
        )
        db.commit()
    t0 = time.perf_counter()
    with TestClient(app, base_url="https://testserver", headers={"Origin": ORIGIN}) as c:
        print(f"arranque + registro: {time.perf_counter() - t0:.1f} s")
        with Session(engine) as db:
            print(
                "modelos:",
                db.execute(select(func.count()).select_from(Model)).scalar_one(),
                "| métricas:",
                db.execute(select(func.count()).select_from(ModelMetric)).scalar_one(),
                "| activos:",
                sorted(db.execute(select(Model.version).where(Model.active)).scalars()),
            )
        assert (
            c.post(
                "/api/auth/login",
                json={"username": "smoke-analyst", "password": "smoke test passphrase"},
            ).status_code
            == 200
        )
        active = c.get("/api/config/active").json()
        assert all(a["loaded"] for a in active), active
        flow_id = int(os.environ["SMOKE_FLOW_ID"])
        row = base64.b64decode(os.environ["SMOKE_ROW_B64"]).decode()
        t0 = time.perf_counter()
        test = c.post(
            "/api/classify/test-flow", json={"flow_id": flow_id, "task": "binaria"}
        ).json()
        print(
            f"flujo de prueba {flow_id}: {(time.perf_counter() - t0) * 1000:.0f} ms",
            [(m["model_type"], m["predicted_class"]) for m in test["results"]],
            "real:",
            test["true_label"],
        )
        t0 = time.perf_counter()
        manual = c.post("/api/classify/manual", json={"task": "binaria", "csv_row": row})
        elapsed = time.perf_counter() - t0
        assert manual.status_code == 201, manual.text
        body = manual.json()
        print(
            f"registro manual (RNF-03, clásicos): {elapsed * 1000:.0f} ms",
            [(m["model_type"], m["state"], m["predicted_class"]) for m in body["results"]],
        )
        assert elapsed < 2.0
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        t0 = time.perf_counter()
        inference = InferenceProcess("/artifacts")
        assert worker.process_one(factory, inference, 60)
        print(f"trabajador (QSVC, 8 qubits): {time.perf_counter() - t0:.1f} s")
        polled = c.get(f"/api/classifications/{body['request_id']}").json()
        q_manual, q_test = polled["results"][2], test["results"][2]
        print("QSVC trabajador:", q_manual["state"], q_manual["predicted_class"], q_manual["score"])
        print("QSVC guardado:  ", q_test["predicted_class"], q_test["score"])
        assert q_manual["state"] == "completado"
        assert q_manual["predicted_class"] == q_test["predicted_class"]
        assert q_manual["score"] == q_test["score"]  # exact since the 256-row padding
        for i in (0, 1):  # RF and XGB computed live == stored predictions of the experiment
            assert polled["results"][i]["predicted_class"] == test["results"][i]["predicted_class"]
            assert abs(polled["results"][i]["score"] - test["results"][i]["score"]) < 1e-9
        # 100-row batch of real test flows through the worker (kernel cache already warm).
        csv_bytes = Path("/smoke/batch.csv").read_bytes()
        ids = [int(i) for i in Path("/smoke/ids.txt").read_text().split()]
        batch = c.post(
            "/api/classify/batch",
            data={"task": "binaria"},
            files={"file": ("lote_real.csv", csv_bytes, "text/csv")},
        ).json()
        assert batch["valid_rows"] == len(ids) and batch["qsvc_enqueued"] == len(ids), batch
        t0 = time.perf_counter()
        while worker.process_one(factory, inference, 60):
            pass
        total = time.perf_counter() - t0
        inference.close()
        results = [
            c.get(f"/api/classifications/{rid}").json()["results"][2]
            for rid in batch["request_ids"]
        ]
        assert all(r["state"] == "completado" for r in results)
        per_flow = sum(r["time_ms"] for r in results) / len(results)
        print(
            f"lote de {len(ids)} filas, QSVC en el trabajador: {total:.2f} s en total, "
            f"{per_flow:.2f} ms de inferencia por flujo"
        )
        with Session(engine) as db:
            row = db.execute(
                select(Model).where(
                    Model.active, Model.model_type == "qsvc", Model.task == "binaria"
                )
            ).scalar_one()
            qsvc_stored = load(Path("/artifacts"), row).predictions
        mismatches = [
            (fid, r["predicted_class"], r["score"])
            for fid, r in zip(ids, results, strict=True)
            if r["predicted_class"] != qsvc_stored.loc[fid, "y_pred"]
            or r["score"] != qsvc_stored.loc[fid, "score"]
        ]
        print(
            f"QSVC del trabajador vs. guardado por el experimento: {len(ids) - len(mismatches)}"
            f"/{len(ids)} idénticos (clase y puntaje exactos)"
        )
        assert not mismatches, mismatches[:3]
        lab_and_simulation(c, factory)
    print("OK")


def synthetic_lab_csv(n: int, seed: int) -> bytes:
    """SYNTHETIC lab data (random numbers, labelled as such): 6 attributes, 2 classes, and an
    IP column that must be excluded or pseudonymized."""
    import numpy as np

    rng = np.random.default_rng(seed)
    lines = ["ip_sintetica,a1,a2,a3,a4,a5,a6,clase"]
    for i in range(n):
        k = i % 2
        values = rng.normal(k, 1.0, size=6).round(6)
        lines.append(
            f"10.9.{i // 250}.{i % 250},{','.join(map(str, values))},"
            f"{'sintetico_b' if k else 'sintetico_a'}"
        )
    return ("\n".join(lines) + "\n").encode()


def lab_and_simulation(c, factory) -> None:
    import hashlib

    from app.trainer import __main__ as trainer

    csv_headers = {"Content-Type": "text/csv"}
    content = synthetic_lab_csv(300, seed=1)
    report = c.post(
        "/api/datasets/analyze",
        content=content,
        headers=csv_headers,
        params={
            "purpose": "entrenamiento",
            "label_column": "clase",
            "pseudonymize": "ip_sintetica",
        },
    ).json()
    assert report["ok"], report["checklist"]
    est = sum(e["seconds"] for e in report["estimate"])
    print(
        f"laboratorio: informe OK, {report['rows_final']} filas, {report['components']} qubits, "
        f"estimación {est:.0f} s"
    )
    ds = c.post(
        "/api/datasets",
        content=content,
        headers=csv_headers,
        params={
            "purpose": "entrenamiento",
            "label_column": "clase",
            "pseudonymize": "ip_sintetica",
            "name": "sintético",
            "raw_sha256": hashlib.sha256(content).hexdigest(),
        },
    ).json()
    training = c.post("/api/trainings", json={"dataset_id": ds["id"]}).json()
    t0 = time.perf_counter()
    assert trainer.process_training(factory, "/config/experiment.yaml")
    detail = c.get(f"/api/trainings/{training['id']}").json()
    assert detail["state"] == "completado", detail
    print(
        f"entrenamiento de los 4 modelos (300 filas sintéticas): {time.perf_counter() - t0:.1f} s; "
        + ", ".join(
            f"{m['model_type']} F1 CV {m['cv_f1_macro']:.3f}"
            for m in detail["classical"] + detail["quantum"]
        )
    )
    other = synthetic_lab_csv(200, seed=2)
    ds2 = c.post(
        "/api/datasets",
        content=other,
        headers=csv_headers,
        params={
            "purpose": "clasificacion",
            "label_column": "clase",
            "name": "sintético 2",
            "raw_sha256": hashlib.sha256(other).hexdigest(),
        },
    ).json()
    job = c.post(
        "/api/dataset-classifications",
        json={"training_id": training["id"], "dataset_id": ds2["id"]},
    ).json()
    assert trainer.process_classification(factory)
    comp = c.get(f"/api/dataset-classifications/{job['id']}").json()
    assert comp["state"] == "completado"
    print(
        "clasificación de conjunto (200 filas): "
        + ", ".join(
            f"{m['model_type']} F1 {m['f1_macro']:.3f} ({m['time_per_flow_ms']:.3f} ms/flujo)"
            for m in comp["classical"] + comp["quantum"]
        )
        + f"; desacuerdos {comp['disagreements']}"
    )

    assert c.post("/api/simulation/start", json={"task": "binaria", "rate": 5}).status_code == 200
    time.sleep(3)
    stopped = c.post("/api/simulation/stop").json()
    alerts = c.get("/api/alerts", params={"page_size": 100}).json()
    sim_alerts = [a for a in alerts["items"] if a["request"]["origin"] == "simulacion"]
    print(
        f"simulación: {stopped['flows']} flujos en ~3 s a 5/s; {len(sim_alerts)} alertas "
        f"(severidades: {sorted({a['severity'] for a in sim_alerts})})"
    )
    assert 13 <= stopped["flows"] <= 17
    return 0


if __name__ == "__main__":
    sys.exit(main())
