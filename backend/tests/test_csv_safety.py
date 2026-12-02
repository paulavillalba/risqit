"""CSV injection protection of every export (kept from the removed alerts tests, 01/12)."""

import pytest

from app.services.export import safe_cell, to_csv


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("=SUM(A1)", "'=SUM(A1)"),
        ("+1", "'+1"),
        ("-cmd", "'-cmd"),
        ("@x", "'@x"),
        ("\tx", "'\tx"),
        ("\rx", "'\rx"),
        ("normal", "normal"),
        (-1.5, "-1,5"),  # numbers are formatted by us: never prefixed
        (3, "3"),
        (0.000125, "0,000125"),
        (None, ""),
        (True, "Sí"),
        (False, "No"),
    ],
)
def test_csv_cells_are_safe(value, expected):
    assert safe_cell(value) == expected


def test_csv_writer_protects_headers_and_rows():
    text = to_csv(["=h", "b"], [["=x", 1.5], [-2, "ok"]])
    assert text.splitlines() == ["'=h;b", "'=x;1,5", "-2;ok"]
