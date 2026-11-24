"""Dataset pre-validation (no database, nothing persisted). All CSVs here are synthetic."""

from pathlib import Path

import numpy as np
import pytest

from app.lab import analysis, csvio, governance
from tests.artifacts import make_results

LIMITS = analysis.Limits(
    max_mb=50,
    min_attributes=2,
    max_classes=10,
    min_rows_per_class=10,
    max_train_rows=2000,
    max_classify_rows=10000,
    retention_days=30,
)
SECRET = "synthetic-secret"


def make_csv(
    rows: list[list], header: list[str], delimiter: str = ",", encoding: str = "utf-8"
) -> bytes:
    lines = [delimiter.join(header)] + [delimiter.join(str(v) for v in r) for r in rows]
    return ("\n".join(lines) + "\n").encode(encoding)


def run(
    content: bytes,
    purpose="entrenamiento",
    label="clase",
    pseudo=(),
    limits=LIMITS,
    secret=SECRET,
    results_dir=Path("/nonexistent"),
    keep_ports=(),
):
    return analysis.analyze(
        content, purpose, label, list(pseudo), limits, secret, results_dir, list(keep_ports)
    )


def synthetic(n_per_class=15, classes=("normal", "anomalo"), seed=0):
    rng = np.random.default_rng(seed)
    rows = []
    for k, cls in enumerate(classes):
        for _ in range(n_per_class):
            rows.append(
                [
                    round(float(rng.normal(k, 1)), 6),
                    round(float(rng.normal(-k, 1)), 6),
                    round(float(rng.normal(0, 1)), 6),
                    cls,
                ]
            )
    return rows, ["a", "b", "c", "clase"]


def failed(report) -> dict[str, str]:
    return {c.item: c.reason for c in report.checklist if not c.ok}


# --- reading ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "delimiter,name",
    [(",", "coma"), (";", "punto y coma"), ("\t", "tabulación"), ("|", "barra vertical")],
)
def test_delimiters_are_detected(delimiter, name):
    rows, header = synthetic()
    result = run(make_csv(rows, header, delimiter))
    assert result.report.delimiter == name and result.report.ok


def test_latin1_is_accepted():
    rows, header = synthetic(classes=("benigno", "maligno"))
    header[2] = "señal"
    result = run(make_csv(rows, header, encoding="latin-1"))
    assert result.report.encoding == "Latin-1" and "señal" in result.report.attributes


@pytest.mark.parametrize(
    "content,expected",
    [
        (b"", "vac"),
        (b"1,2,3\n4,5,6\n", "encabezado"),
        (b"a,b,c\n1,2\n3,4,5\n", "malformado"),
        (b"a,a,b\n1,2,3\n", "repite"),
        (b"a,b\n", "sin filas"),
        (b"a,b\x00\n1,2\n", "bytes nulos"),
        (b'a,b\n"1,2\n', "malformado"),
    ],
)
def test_unreadable_files_fail_with_a_reason(content, expected):
    result = run(content)
    assert not result.report.ok and result.frame is None
    reason = " ".join(r or "" for r in failed(result.report).values())
    assert expected in reason.lower()


def test_too_many_columns():
    header = [f"c{i}" for i in range(csvio.MAX_COLUMNS + 1)]
    result = run(make_csv([[1] * len(header)], header), label=None)
    assert "máximo" in " ".join(r or "" for r in failed(result.report).values())


# --- governance ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name,values,kind",
    [
        ("Source IP", ["1.2.3.4"], "ip"),
        ("x", ["10.0.0.1", "192.168.1.7", "8.8.8.8"], "ip"),
        ("x", ["2001:db8::1", "fe80::1"], "ip"),
        ("x", ["aa:bb:cc:dd:ee:ff", "00-11-22-33-44-55"], "mac"),
        ("x", ["ana@example.com", "b@test.org"], "email"),
        ("x", ["https://example.com/a", "http://x.org"], "host_url"),
        ("x", ["srv01.example.com", "db.local.net"], "host_url"),
        ("username", ["ana"], "usuario"),
        ("Flow ID", ["123"], "identificador"),
        ("Timestamp", ["2026-11-23 10:00"], "identificador"),
    ],
)
def test_personal_data_detection(name, values, kind):
    assert governance.detect(name, values) == kind


def test_regular_attributes_are_not_flagged():
    for name in ("Flow Duration", "Fwd IAT Mean", "Init_Win_bytes_forward"):
        assert governance.detect(name, ["1", "2.5"]) is None


@pytest.mark.parametrize(
    "name",
    [
        "Destination Port",
        "Source Port",
        "port",
        "puerto",
        "Puerto destino",
        "puerto_origen",
        "sport",
        "dport",
        "src_port",
        "dst_port",
        "srcPort",
        "DstPort",
        "L4_DST_PORT",
        "ports",
    ],
)
def test_port_names_are_detected(name):
    assert governance.is_port(name)


@pytest.mark.parametrize(
    "name", ["transport_bytes", "report", "support", "PortScan_count", "Flow Duration", "passport"]
)
def test_non_port_names_are_not_detected(name):
    assert not governance.is_port(name)


def test_port_columns_are_excluded_with_the_shortcut_reason():
    rows, header = synthetic()
    header = ["Destination Port", "sport", *header]
    rows = [[80, 40000 + i, *r] for i, r in enumerate(rows)]
    result = run(make_csv(rows, header))
    assert result.report.ok
    for name in ("Destination Port", "sport"):
        col = next(c for c in result.report.columns if c.name == name)
        assert col.role == "excluida" and col.personal_data is None
        assert col.reason.startswith("Atajo: identifica el servicio, no el comportamiento")
    assert result.report.attributes == ["a", "b", "c"]
    assert "Destination Port" not in result.frame.columns and "sport" not in result.frame.columns


def port_csv() -> bytes:
    rows, header = synthetic()
    return make_csv(
        [[80, 40000 + i, *r] for i, r in enumerate(rows)], ["Destination Port", "sport", *header]
    )


def test_port_columns_are_flagged_and_excluded_by_default():
    report = run(port_csv()).report
    cols = {c.name: c for c in report.columns}
    assert cols["Destination Port"].port and cols["sport"].port and not cols["a"].port
    assert report.ports_kept == []


def test_analyst_can_opt_back_in_per_port_column_with_a_warning():
    result = run(port_csv(), keep_ports=["sport"])
    report = result.report
    assert report.ok and report.ports_kept == ["sport"]
    cols = {c.name: c for c in report.columns}
    assert cols["sport"].role == "atributo" and cols["sport"].port
    assert cols["sport"].reason.startswith("Atajo: identifica el servicio, no el comportamiento")
    assert "a pedido del analista" in cols["sport"].reason
    assert cols["Destination Port"].role == "excluida"  # the other one stays excluded
    assert report.attributes == ["sport", "a", "b", "c"]
    assert "sport" in result.frame.columns and "Destination Port" not in result.frame.columns


def test_only_detected_port_columns_can_be_kept():
    report = run(port_csv(), keep_ports=["a"]).report
    assert not report.ok
    assert "no lo son: a" in failed(report)["Columnas de puertos a incluir"]


def test_personal_columns_are_excluded_by_default_and_pseudonymized_on_request():
    rows, header = synthetic()
    header = ["ip_origen", *header]
    rows = [[f"10.0.0.{i % 250}", *r] for i, r in enumerate(rows)]
    excluded = run(make_csv(rows, header))
    col = next(c for c in excluded.report.columns if c.name == "ip_origen")
    assert col.role == "excluida" and col.personal_data == "ip"
    assert "ip_origen" not in excluded.report.attributes
    assert not any(c.startswith("__seud__") for c in excluded.frame.columns)

    pseudo = run(make_csv(rows, header), pseudo=["ip_origen"])
    values = pseudo.frame["__seud__ip_origen"]
    assert all(v.startswith("seud_") for v in values)
    assert not any("10.0.0." in v for v in values)
    assert values.iloc[0] == governance.pseudonymize(SECRET, "ip_origen", "10.0.0.0")
    assert "ip_origen" not in pseudo.report.attributes  # never a model attribute


def test_pseudonymization_rules():
    rows, header = synthetic()
    r = run(make_csv(rows, header), pseudo=["a"])
    assert "no lo son: a" in failed(r.report)["Columnas a seudonimizar"]
    header2 = ["email", *header]
    rows2 = [[f"u{i}@example.com", *x] for i, x in enumerate(rows)]
    no_secret = run(make_csv(rows2, header2), pseudo=["email"], secret="")
    assert "PSEUDONYM_SECRET" in failed(no_secret.report)["Columnas a seudonimizar"]


# --- cleaning (exact counts) ------------------------------------------------------------------


def test_cleaning_rules_with_exact_counts():
    rows, header = synthetic(n_per_class=20)
    rows[0][0] = "nan"
    rows[1][1] = "inf"
    rows[2][2] = ""
    rows[3][3] = ""  # empty label
    rows.append(list(rows[10]))  # exact duplicate (normal)
    rows.append(list(rows[11]))
    rows.append([*rows[12][:3], "anomalo"])  # contradicts rows[12] (normal): both go
    header.insert(3, "constante")
    for r in rows:
        r.insert(3, 7)
    result = run(make_csv(rows, header))
    rules = {c.rule: c for c in result.report.cleaning}
    assert rules["etiqueta_vacia"].rows_removed == 1
    assert rules["no_finitos"].rows_removed == 3
    assert rules["no_finitos"].by_class == {"normal": 3}
    assert rules["duplicados_exactos"].rows_removed == 2
    assert rules["duplicados_contradictorios"].rows_removed == 2
    assert result.report.constant_columns_removed == ["constante"]
    assert result.report.attributes == ["a", "b", "c"]
    assert result.report.rows_final == 43 - 1 - 3 - 2 - 2
    assert {c.name: c.rows_after for c in result.report.classes} == {"normal": 15, "anomalo": 20}


def test_classification_sets_only_drop_unclassifiable_rows():
    rows, header = synthetic()
    rows.append(list(rows[0]))  # duplicate stays: it is something the user wants classified
    rows[1][0] = "inf"
    result = run(make_csv([r[:3] for r in rows], header[:3]), purpose="clasificacion", label=None)
    assert result.report.ok
    assert [c.rule for c in result.report.cleaning] == ["no_finitos"]
    assert result.report.rows_final == len(rows) - 1


def test_non_numeric_columns_are_excluded_with_example():
    rows, header = synthetic()
    header.insert(0, "protocolo")
    rows = [["tcp" if i % 2 else "udp", *r] for i, r in enumerate(rows)]
    col = next(c for c in run(make_csv(rows, header)).report.columns if c.name == "protocolo")
    assert col.role == "excluida" and "No numérica" in col.reason


# --- limits and task ------------------------------------------------------------------------------


def test_task_inference_and_components():
    rows, header = synthetic()
    binary = run(make_csv(rows, header)).report
    assert binary.task == "binaria" and binary.components == 3
    rows3, h3 = synthetic(classes=("x", "y", "z"))
    assert run(make_csv(rows3, h3)).report.task == "multiclase"


def test_class_and_attribute_limits():
    rows, header = synthetic(n_per_class=9)
    assert "Al menos 10 filas por clase" in failed(run(make_csv(rows, header)).report)
    rows1, h1 = synthetic(classes=("solo",))
    assert "Entre 2 y 10 clases" in failed(run(make_csv(rows1, h1)).report)
    rows11, h11 = synthetic(classes=tuple(f"k{i}" for i in range(11)))
    assert "Entre 2 y 10 clases" in failed(run(make_csv(rows11, h11)).report)
    one_attr = [[r[0], r[3]] for r in synthetic()[0]]
    r = run(make_csv(one_attr, ["a", "clase"])).report
    assert "Al menos 2 atributos numéricos después de limpiar" in failed(r)
    no_label = run(make_csv(*synthetic()), label=None).report
    assert "Columna de etiqueta" in failed(no_label)
    assert no_label.label_options[0].name == "clase" and no_label.label_options[0].suggested
    missing = run(make_csv(*synthetic()), label="nope").report
    assert "no existe" in failed(missing)["Columna de etiqueta"]


def test_stratified_subsample_keeps_proportions_and_is_deterministic():
    rows, header = synthetic(n_per_class=60)
    rows += synthetic(n_per_class=30, classes=("raro",), seed=1)[0]
    limits = analysis.Limits(**{**LIMITS.__dict__, "max_train_rows": 50})
    a = run(make_csv(rows, header), limits=limits)
    b = run(make_csv(rows, header), limits=limits)
    assert a.report.subsample.applied and a.report.rows_final == 50
    assert {c.name: c.rows_after for c in a.report.classes} == {
        "anomalo": 20,
        "normal": 20,
        "raro": 10,
    }
    assert a.frame["__fila__"].tolist() == b.frame["__fila__"].tolist()


def test_estimate_uses_measured_times(tmp_path):
    make_results(tmp_path)  # synthetic summaries (only multiclass has 50 % conditions)
    rows, header = synthetic(classes=("x", "y", "z"))
    report = run(make_csv(rows, header), results_dir=tmp_path).report
    assert {e.model_type for e in report.estimate} == {"rf", "xgb", "qsvc", "svm"}
    assert "cota superior" in report.estimate_note
    binary = run(make_csv(*synthetic()), results_dir=tmp_path).report
    assert binary.estimate == []  # no measurements for that task: no made-up figure


def test_nothing_is_written(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    run(make_csv(*synthetic()))
    assert list(tmp_path.iterdir()) == []
