"""Declarative base shared by every ORM model.

Table and column names are Spanish camelCase (docs/db-schema.md, section 1). SQLAlchemy quotes
every identifier that contains an uppercase letter, so they only need to be spelled exactly once,
in `mapped_column("nombreColumna", ...)`. Constraint and index names are deterministic.
"""

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

NAMING_CONVENTION = {
    "pk": "pk_%(table_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
