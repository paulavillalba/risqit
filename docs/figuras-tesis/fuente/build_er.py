"""Build the ER figures (dark and light; full diagram plus one page per area)."""

from __future__ import annotations

import sys
from pathlib import Path

from core import export_png, write_drawio
from er_model import load, measure
from er_render import ERPage
from layouts_er import PAGES

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
only = sys.argv[2:]  # optional page keys for quick iteration

tables, fks, enums = load(Path(__file__).with_name("schema.json"))
measure(tables, enums)

pages = []
for key, spec in PAGES.items():
    if only and key not in only:
        continue
    pg = ERPage(spec["title"], tables, fks, enums, spec["tables"], spec["enums"], spec["legend"], spec["size"],
                areas=spec.get("areas"))
    pages.append((key, pg))
    print(f"{key}: {len(pg.placed)} tablas ({sum(p.ghost for p in pg.placed.values())} de referencia), "
          f"{len(pg.fks)} FK, {len(pg.enums)} enums, {pg.crossings} cruces")

for theme in ("oscuro", "claro"):
    base = f"modelo-datos-{theme}"
    dio = []
    for key, pg in pages:
        name = base if key == "completo" else f"{base}-{key}"
        svg = OUT / f"{name}.svg"
        svg.write_text(pg.svg(theme), encoding="utf-8")
        export_png(svg, OUT / f"{name}.png", width_px=pg.W * 3)
        dio.append(pg.dio(theme))
    if not only:
        write_drawio(OUT / f"{base}.drawio", dio)
