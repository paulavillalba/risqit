"""ER content from the live schema dump (schema.json): tables, columns, keys, uniques, enums."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from core import snap, text_w

HEADER_H, ROW_H, FOOT_H = 36, 24, 18
NAME_PX, TYPE_PX, HEAD_PX, FOOT_PX = 12.0, 10.5, 13.0, 10.0
NAME_X = 46  # icon slot 10..24, diamond 30..38
TYPE_ALIAS = {
    "timestamp with time zone": "timestamptz",
    "character(64)": "char(64)",
    "double precision": "float8",
}

AREAS = {
    "acceso": ("Acceso y auditoría", ["perfil", "perfilPermiso", "permiso", "usuario", "sesion", "registroEvento"]),
    "modelos": ("Modelos y clasificación", ["modelo", "metricaModelo", "solicitud", "clasificacion"]),
    "alertas": ("Alertas", ["alerta", "comentarioAlerta", "retroalimentacion"]),
    "laboratorio": ("Laboratorio", ["conjuntoDatos", "claseConjunto", "entrenamiento", "modeloEntrenado", "clasificacionConjunto"]),
    "sistema": ("Sistema (sin claves foráneas)", ["configuracion", "trabajador"]),
}


@dataclass
class Col:
    name: str
    type: str
    notnull: bool
    pk: bool = False
    fk: tuple | None = None  # (table, column)
    unique: bool = False
    enum: bool = False


@dataclass
class Table:
    name: str
    cols: list[Col]
    foot: list[str] = field(default_factory=list)  # composite / expression uniques
    w: int = 0
    h: int = 0

    def row_y(self, col_name: str) -> int:
        i = [c.name for c in self.cols].index(col_name)
        return HEADER_H + ROW_H * i + ROW_H // 2


@dataclass
class Enum:
    name: str
    values: list[str]
    ncols: int = 1
    w: int = 0
    h: int = 0
    colw: int = 0


@dataclass
class FK:
    table: str
    col: str
    ref: str
    refcol: str
    ondelete: str


def load(path: Path):
    d = json.loads(path.read_text())
    cons = d["constraints"]
    tables: dict[str, Table] = {}
    enum_names = {e["name"] for e in d["enums"]}
    for t in d["tables"]:
        if t["name"] == "alembic_version":
            continue
        cols = []
        for c in t["columns"]:
            ty = c["type"].strip('"')
            cols.append(Col(c["name"], TYPE_ALIAS.get(ty, ty), c["notnull"], enum=ty in enum_names))
        tables[t["name"]] = Table(t["name"], cols)
    fks = []
    for c in cons:
        if c["table"] not in tables:
            continue
        t = tables[c["table"]]
        bycol = {x.name: x for x in t.cols}
        if c["type"] == "p":
            for n in c["cols"]:
                bycol[n].pk = True
        elif c["type"] == "f":
            bycol[c["cols"][0]].fk = (c["reftable"], c["refcols"][0])
            fks.append(FK(c["table"], c["cols"][0], c["reftable"], c["refcols"][0],
                          {"c": "CASCADE", "r": "RESTRICT", "a": "NO ACTION", "n": "SET NULL"}[c["ondelete"]]))
        elif c["type"] == "u":
            if len(c["cols"]) == 1:
                bycol[c["cols"][0]].unique = True
            else:
                t.foot.append(f"UQ ({', '.join(c['cols'])})")
    for u in d["uniqueidx"] or []:
        t = tables[u["table"]]
        m = re.search(r"USING btree \((.*)\)( WHERE (.*))?$", u["def"])
        expr = m.group(1).replace('"', "")
        t.foot.append(f"UQ ({expr})" + (f" WHERE {m.group(3).replace(chr(34), '')}" if m.group(3) else ""))
    enums = {e["name"]: Enum(e["name"], e["values"]) for e in d["enums"]}
    return tables, fks, enums


def wrap(text: str, maxw: float, size: float) -> list[str]:
    words = re.split(r"(?<=,) ", text)
    lines, cur = [], ""
    for w in words:
        cand = (cur + " " + w) if cur else w
        if cur and text_w(cand, size=size) > maxw:
            lines.append(cur)
            cur = "    " + w
        else:
            cur = cand
    lines.append(cur)
    return lines


def measure(tables: dict[str, Table], enums: dict[str, Enum], max_foot_w=300):
    for t in tables.values():
        w = text_w(t.name, weight=600, size=HEAD_PX) + 40
        for c in t.cols:
            badge = 26 if c.unique else 0
            w = max(w, NAME_X + text_w(c.name, weight=500 if c.pk else 400, size=NAME_PX) + 20 + badge
                    + text_w(c.type, size=TYPE_PX) + 12)
        w = snap(max(w, 208))
        lines = []
        for f in t.foot:
            lines += wrap(f, max(w, max_foot_w) - 24, FOOT_PX)
        for ln in lines:
            w = max(w, snap(text_w(ln, size=FOOT_PX) + 24))
        t.foot_lines = lines
        t.w = w
        t.h = HEADER_H + ROW_H * len(t.cols) + (FOOT_H * len(lines) + 12 if lines else 0)
        t.h = snap(t.h)
    for e in enums.values():
        n = len(e.values)
        e.ncols = 1 if n <= 12 else (2 if n <= 20 else 3)
        per = -(-n // e.ncols)
        e.colw = snap(max(text_w(v, size=NAME_PX) for v in e.values) + 44)
        e.w = snap(max(e.colw * e.ncols, text_w(e.name, weight=600, size=HEAD_PX) + 70))
        e.colw = e.w // e.ncols
        e.h = snap(HEADER_H + 22 * per + 8)
