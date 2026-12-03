"""Contract 3.1.0: training names (default, rename by the owner, audit) and the filters of the
trainings list (name and owner), which never widen what a user can see. Synthetic data only."""

import re

from app.db.enums import EventType
from tests.conftest import logged_in
from tests.test_lab_api import confirm, ip_csv
from tests.test_recovery_mail import events

DEFAULT = re.compile(r"^Sintético · \d{2}/\d{2}/\d{4} \d{2}:\d{2}$")


def test_default_name_explicit_name_and_rename_by_owner(db_url, db):
    ana = logged_in(db, "synthetic-ana", "Investigador")
    admin = logged_in(db, "synthetic-admin")
    ds = confirm(ana, ip_csv()).json()
    first = ana.post("/api/trainings", json={"dataset_id": ds["id"]}).json()
    assert DEFAULT.match(first["name"]), first["name"]
    named = ana.post("/api/trainings", json={"dataset_id": ds["id"], "name": "  Prueba   A "})
    assert named.status_code == 201 and named.json()["name"] == "Prueba A"
    assert first["user_id"] == named.json()["user_id"]

    r = ana.patch(f"/api/trainings/{first['id']}", json={"name": "Línea de base"})
    assert r.status_code == 200 and r.json()["name"] == "Línea de base"
    assert ana.get(f"/api/trainings/{first['id']}").json()["name"] == "Línea de base"
    assert ana.patch(f"/api/trainings/{first['id']}", json={"name": "   "}).status_code == 422
    too_long = ana.patch(f"/api/trainings/{first['id']}", json={"name": "x" * 121})
    assert too_long.status_code == 422
    # the administrator sees it but cannot rename it; nobody renames what they cannot see
    assert admin.patch(f"/api/trainings/{first['id']}", json={"name": "Otro"}).status_code == 403
    beto = logged_in(db, "synthetic-beto", "Investigador")
    assert beto.patch(f"/api/trainings/{first['id']}", json={"name": "Otro"}).status_code == 404
    assert ana.patch("/api/trainings/999999", json={"name": "Otro"}).status_code == 404

    [event] = events(db, EventType.TRAINING_UPDATED)
    assert event.detail == {
        "idEntrenamiento": first["id"],
        "nombre": {"antes": first["name"], "despues": "Línea de base"},
    }
    # renaming to the same name changes nothing and audits nothing
    assert ana.patch(f"/api/trainings/{first['id']}", json={"name": "Línea de base"}).is_success
    assert len(events(db, EventType.TRAINING_UPDATED)) == 1
    created = events(db, EventType.TRAINING_CREATED)
    assert [e.detail["nombre"] for e in created] == [first["name"], "Prueba A"]


def test_list_filters_by_name_and_owner_without_widening_visibility(db_url, db):
    ana = logged_in(db, "synthetic-ana", "Investigador")
    beto = logged_in(db, "synthetic-beto", "Investigador")
    admin = logged_in(db, "synthetic-admin")
    reader = logged_in(db, "synthetic-reader", "Lector")
    mine = confirm(ana, ip_csv()).json()
    theirs = confirm(beto, ip_csv(n_per_class=16)).json()
    a1 = ana.post("/api/trainings", json={"dataset_id": mine["id"], "name": "Kernel 50%"}).json()
    a2 = ana.post("/api/trainings", json={"dataset_id": mine["id"], "name": "Árboles"}).json()
    b1 = beto.post("/api/trainings", json={"dataset_id": theirs["id"], "name": "kernel 5%"}).json()

    def ids(client, **params):
        r = client.get("/api/trainings", params=params)
        assert r.status_code == 200
        return [t["id"] for t in r.json()]

    for viewer in (admin, reader):  # see everyone's
        assert ids(viewer) == [b1["id"], a2["id"], a1["id"]]
        assert ids(viewer, q="KERNEL") == [b1["id"], a1["id"]]  # case-insensitive
        assert ids(viewer, q="5%") == [b1["id"]]  # % is literal, not a wildcard
        assert ids(viewer, q="_") == []
        assert ids(viewer, user_id=a1["user_id"]) == [a2["id"], a1["id"]]
        assert ids(viewer, q="kernel", user_id=b1["user_id"]) == [b1["id"]]
        assert ids(viewer, q="   ") == ids(viewer)
    # an Investigador only ever gets their own, whatever the filters say
    assert ids(ana) == [a2["id"], a1["id"]]
    assert ids(ana, user_id=b1["user_id"]) == []
    assert ids(ana, q="kernel") == [a1["id"]]
    assert ana.get("/api/trainings", params={"user_id": "x"}).status_code == 422
