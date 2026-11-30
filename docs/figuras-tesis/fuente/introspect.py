"""Read the ORM domain (classes, attributes, relationships, enums, methods) as JSON."""
import inspect as pyinspect, json, sys, typing
from enum import StrEnum
from sqlalchemy import inspect
from sqlalchemy import Enum as SAEnum
import app.db.models as M
from app.db.base import Base
from app.db import enums as E

out = {"classes": [], "enums": [], "relationships": []}
used_enums = set()
for mapper in sorted(Base.registry.mappers, key=lambda m: m.class_.__name__):
    cls = mapper.class_
    table = mapper.local_table
    hints = typing.get_type_hints(cls, globalns=vars(M))
    attrs = []
    for prop in mapper.column_attrs:
        col = prop.columns[0]
        h = hints.get(prop.key)
        inner = typing.get_args(h)[0] if h is not None else None
        enum_name = None
        if isinstance(col.type, SAEnum) and col.type.enum_class is not None:
            enum_name = E.PG_ENUM_NAMES[col.type.enum_class]; used_enums.add(col.type.enum_class)
        attrs.append({"py": prop.key, "db": col.name, "pytype": str(inner).replace("typing.", "") if inner is not None else None,
                      "enum": enum_name, "nullable": col.nullable, "pk": col.primary_key,
                      "fk": [fk.target_fullname for fk in col.foreign_keys],
                      "ondelete": [fk.ondelete for fk in col.foreign_keys]})
    methods = [n for n, v in vars(cls).items() if pyinspect.isfunction(v) or isinstance(v, (classmethod, staticmethod, property))]
    out["classes"].append({"py": cls.__name__, "table": table.name, "attrs": attrs, "methods": methods})
    for rel in mapper.relationships:
        out["relationships"].append({"owner": cls.__name__, "key": rel.key, "target": rel.mapper.class_.__name__,
            "uselist": rel.uselist, "delete_orphan": rel.cascade.delete_orphan, "cascade": sorted(rel.cascade),
            "back_populates": rel.back_populates, "direction": rel.direction.name,
            "fk_cols": [c.name for c in rel._calculated_foreign_keys]})
for ec in E.PG_ENUM_NAMES:
    out["enums"].append({"py": ec.__name__, "pg": E.PG_ENUM_NAMES[ec], "values": [m.value for m in ec], "mapped": ec in used_enums})
out["other_enums"] = [n for n, v in vars(E).items() if isinstance(v, type) and issubclass(v, StrEnum) and v is not StrEnum and v not in E.PG_ENUM_NAMES]
json.dump(out, sys.stdout, indent=1, ensure_ascii=False)
