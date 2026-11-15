"""Declarative base shared by every ORM model (tables arrive in increment 4)."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
