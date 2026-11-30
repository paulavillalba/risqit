"""UML domain model from the SQLAlchemy introspection (domain.json) plus the live uniques (schema.json).

Rules (also printed in the figure legend and the README):
- class name = table name in PascalCase; attributes = non-FK mapped columns (FKs are the associations);
- composition: the child row is deleted with the parent (ORM cascade delete-orphan or ON DELETE CASCADE);
- aggregation: the parent maps a collection of children (relationship uselist) without delete cascade;
- association: any other foreign key;
- dependency: a class has an attribute typed by an enumeration;
- multiplicity at the parent end: 1 if the FK is NOT NULL, 0..1 if nullable; at the child end: 0..1 if
  the FK is UNIQUE, 0..n if the FK is unique together with an n-valued enum column, else 0..*.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from core import snap, text_w

FAM = "Arimo"
PX = 12.0
HEAD_H, LINE_H, PAD = 28, 18, 6


def pascal(s: str) -> str:
    return s[0].upper() + s[1:]


@dataclass
class UClass:
    name: str
    table: str
    py: str
    attrs: list[str]
    ops: list[str]
    w: int = 0
    h: int = 0
    attr_h: int = 0


@dataclass
class UEnum:
    name: str
    values: list[str]
    ncols: int = 1
    w: int = 0
    h: int = 0


@dataclass
class Rel:
    kind: str  # association | composition | aggregation | dependency | assoc_class
    a: str  # whole/parent (or dependent class for dependency)
    b: str  # part/child (or enum for dependency)
    mult_a: str = ""
    mult_b: str = ""
    note: str = ""
    via: list = field(default_factory=list)


def clean_type(t: str | None, enum: str | None) -> tuple[str, bool]:
    if enum:
        return enum, " | None" in (t or "")
    nullable = " | None" in t
    t = t.replace(" | None", "")
    t = re.sub(r"<class '([\w.]+)'>", r"\1", t)
    t = {"datetime.datetime": "datetime", "decimal.Decimal": "Decimal", "uuid.UUID": "UUID"}.get(t, t)
    if t.startswith("dict"):
        t = "dict"
    if t == "Any":
        t = "JSON"
    return t, nullable


def load(domain_path: Path, schema_path: Path):
    d = json.loads(domain_path.read_text())
    sch = json.loads(schema_path.read_text())
    by_py = {c["py"]: c for c in d["classes"]}
    classes: dict[str, UClass] = {}
    enum_of_class: dict[str, list[str]] = {}
    for c in d["classes"]:
        attrs, deps = [], []
        for a in c["attrs"]:
            if a["fk"]:
                continue
            t, nullable = clean_type(a["pytype"], a["enum"])
            nullable = nullable or a["nullable"] and not a["pk"]
            s = f"- {a['db']}: {t}" + (" [0..1]" if nullable else "") + (" {id}" if a["pk"] else "")
            attrs.append(s)
            if a["enum"] and a["enum"] not in deps:
                deps.append(a["enum"])
        ops = [m for m in c["methods"] if m != "__init__"]  # __init__ is SQLAlchemy's generated constructor
        name = pascal(c["table"])
        classes[name] = UClass(name, c["table"], c["py"], attrs, [f"+ {m}()" for m in ops])
        enum_of_class[name] = deps
    enums = {e["pg"]: UEnum(e["pg"], e["values"]) for e in d["enums"]}
    enum_sizes = {e["name"]: len(e["values"]) for e in sch["enums"]}
    coltype = {(t["name"], col["name"]): col["type"].strip('"') for t in sch["tables"] for col in t["columns"]}
    uniques = [c for c in sch["constraints"] if c["type"] == "u"]

    tname = {c["table"]: pascal(c["table"]) for c in d["classes"]}
    rel_by_owner = {}
    for r in d["relationships"]:
        rel_by_owner.setdefault(r["owner"], []).append(r)

    rels: list[Rel] = []
    assoc_class_fks = []
    for c in d["classes"]:
        child = tname[c["table"]]
        for a in c["attrs"]:
            if not a["fk"]:
                continue
            ref_table = a["fk"][0].split(".")[0]
            parent = tname[ref_table]
            parent_py = next(x["py"] for x in d["classes"] if x["table"] == ref_table)
            if c["table"] == "perfilPermiso":
                assoc_class_fks.append((parent, a))
                continue
            cascade_db = a["ondelete"][0] == "CASCADE"
            coll = [r for r in rel_by_owner.get(parent_py, []) if r["target"] == c["py"] and r["uselist"]]
            orphan = any(r["delete_orphan"] for r in coll)
            if cascade_db or orphan:
                kind = "composition"
            elif coll:
                kind = "aggregation"
            else:
                kind = "association"
            mult_parent = "0..1" if a["nullable"] else "1"
            mult_child = "0..*"
            for u in uniques:
                if u["table"] != c["table"] or a["db"] not in u["cols"]:
                    continue
                if len(u["cols"]) == 1:
                    mult_child = "0..1"
                elif len(u["cols"]) == 2:
                    other = [x for x in u["cols"] if x != a["db"]][0]
                    ty = coltype[(c["table"], other)]
                    if ty in enum_sizes:
                        mult_child = f"0..{enum_sizes[ty]}"
            why = []
            if cascade_db:
                why.append("ON DELETE CASCADE")
            if orphan:
                why.append("cascade delete-orphan")
            if kind == "aggregation":
                why.append(f"colección {next(r['key'] for r in coll)} sin borrado en cascada")
            rels.append(Rel(kind, parent, child, mult_parent, mult_child, note=", ".join(why), via=[a["db"]]))
    # association class perfil * -- * permiso through PerfilPermiso
    if assoc_class_fks:
        (p1, a1), (p2, a2) = assoc_class_fks
        rels.append(Rel("assoc_class", p1, p2, "0..*", "0..*", note="PerfilPermiso", via=[a1["db"], a2["db"]]))
    for cname, deps in enum_of_class.items():
        for e in deps:
            rels.append(Rel("dependency", cname, e))
    return classes, enums, rels, d.get("other_enums", [])


def measure(classes, enums):
    for c in classes.values():
        w = text_w(c.name, FAM, 700, PX + 1) + 40
        for a in c.attrs + c.ops:
            w = max(w, text_w(a, FAM, 400, PX) + 2 * PAD + 8)
        c.w = snap(max(w, 160))
        c.attr_h = snap(LINE_H * len(c.attrs) + 2 * PAD, 4)
        ops_h = LINE_H * len(c.ops) + 2 * PAD if c.ops else 12
        c.ops_h = ops_h
        c.h = snap(HEAD_H + c.attr_h + ops_h)
    for e in enums.values():
        n = len(e.values)
        e.ncols = 1 if n <= 16 else 2
        per = -(-n // e.ncols)
        colw = max(text_w(v, FAM, 400, PX) for v in e.values) + 2 * PAD + 10
        e.colw = colw
        e.w = snap(max(colw * e.ncols, text_w(e.name, FAM, 700, PX + 1) + 30, text_w("«enumeration»", FAM, 400, PX) + 30))
        e.colw = e.w / e.ncols
        e.h = snap(40 + LINE_H * per + 2 * PAD)
