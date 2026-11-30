"""Build the UML class diagram (full plus one page per package)."""

from __future__ import annotations

import sys
from pathlib import Path

from core import export_png, write_drawio
from uml_model import load, measure
from uml_render import UMLPage

HERE = Path(__file__).parent
OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
only = sys.argv[2:]

classes, enums, rels, other = load(HERE / "domain.json", HERE / "schema.json")
measure(classes, enums)

FULL = {
    # acceso y auditoría
    "Permiso": (64, 128), "Perfil": (456, 128), "PerfilPermiso": (264, 320),
    "Usuario": (760, 320), "Sesion": (64, 472), "RegistroEvento": (64, 704), "enumTipoEvento": (360, 704),
    # laboratorio
    "ConjuntoDatos": (1232, 128), "Entrenamiento": (1720, 128), "ModeloEntrenado": (2088, 128),
    "ClasificacionConjunto": (1720, 432), "ClaseConjunto": (1232, 584),
    "enumPropositoConjunto": (1232, 776), "enumMotivoEliminacion": (1472, 776),
    # modelos y clasificación
    "Modelo": (64, 1216), "Clasificacion": (392, 1216), "Solicitud": (752, 1216),
    "MetricaModelo": (64, 1600), "enumAlcanceMetrica": (392, 1600), "enumMetrica": (608, 1600),
    "enumTarea": (856, 1600), "enumOrigenFlujo": (856, 1744),
    # alertas
    "Alerta": (1160, 1216), "ComentarioAlerta": (1488, 1216), "Retroalimentacion": (1160, 1448),
    "enumEstadoAlerta": (1560, 1448), "enumOrigenRetroalimentacion": (1504, 1640),
    # sistema
    "Configuracion": (1880, 1216), "enumClaveConfiguracion": (1880, 1400),
    "Trabajador": (2200, 1216), "enumTipoTrabajador": (2200, 1400),
    # compartidas
    "enumClase": (1160, 2032), "enumTipoModelo": (1352, 2032), "enumEstadoTrabajo": (1576, 2032),
}

PAGES = {
    "completo": dict(title="Completo", layout=FULL, size=(2488, 2400), legend=(64, 2264)),
    "acceso": dict(title="Acceso y auditoría", packages=["acceso"], size=(1240, 1240), legend=(64, 1112), layout={
        "Permiso": (64, 128), "Perfil": (456, 128), "PerfilPermiso": (264, 320),
        "Usuario": (760, 320), "Sesion": (64, 472), "RegistroEvento": (64, 704), "enumTipoEvento": (360, 704)}),
    "modelos": dict(title="Modelos y clasificación", packages=["modelos", "compartidas"], size=(1240, 1320), legend=(64, 1192), layout={
        "Modelo": (64, 128), "Clasificacion": (392, 128), "Solicitud": (752, 128), "Usuario": (1096, 160),
        "MetricaModelo": (64, 512), "enumAlcanceMetrica": (392, 512), "enumMetrica": (608, 512),
        "enumTarea": (856, 512), "enumOrigenFlujo": (856, 656),
        "enumClase": (64, 968), "enumTipoModelo": (256, 968), "enumEstadoTrabajo": (480, 968)}),
    "alertas": dict(title="Alertas", packages=["alertas", "compartidas"], size=(1120, 860), legend=(64, 728), layout={
        "Solicitud": (64, 128), "Usuario": (64, 384),
        "Alerta": (392, 128), "ComentarioAlerta": (760, 128), "Retroalimentacion": (392, 368),
        "enumEstadoAlerta": (816, 368), "enumOrigenRetroalimentacion": (816, 560),
        "enumClase": (64, 608)}),
    "laboratorio": dict(title="Laboratorio", packages=["laboratorio", "compartidas"], size=(1320, 1120), legend=(64, 992), layout={
        "Usuario": (64, 128), "ConjuntoDatos": (360, 128), "Entrenamiento": (848, 128), "ModeloEntrenado": (848, 440),
        "ClasificacionConjunto": (848, 672), "ClaseConjunto": (360, 584),
        "enumPropositoConjunto": (360, 776), "enumMotivoEliminacion": (568, 776),
        "enumTipoModelo": (1248, 440), "enumEstadoTrabajo": (1248, 128)}),
    "sistema": dict(title="Sistema", packages=["sistema"], size=(960, 560), legend=(64, 432), layout={
        "Configuracion": (64, 128), "enumClaveConfiguracion": (400, 128),
        "Trabajador": (680, 128), "enumTipoTrabajador": (680, 320)}),
}

pages = []
for key, spec in PAGES.items():
    if only and key not in only:
        continue
    pg = UMLPage(spec["title"], classes, enums, rels, spec["layout"], spec["size"], spec.get("packages"), spec["legend"])
    kinds = {}
    for r, *_ in pg.routes:
        kinds[r.kind] = kinds.get(r.kind, 0) + 1
    ncls = sum(1 for b in pg.boxes.values() if b.kind == "class" and not b.ghost)
    print(f"{key}: {ncls} clases, {sum(1 for b in pg.boxes.values() if b.ghost)} de referencia, "
          f"{sum(1 for b in pg.boxes.values() if b.kind == 'enum')} enums, relaciones {kinds}")
    pages.append((key, pg))
    name = "diagrama-clases" if key == "completo" else f"diagrama-clases-{key}"
    svg = OUT / f"{name}.svg"
    svg.write_text(pg.svg(), encoding="utf-8")
    export_png(svg, OUT / f"{name}.png", width_px=pg.W * 3)
if not only:
    write_drawio(OUT / "diagrama-clases.drawio", [pg.dio() for _, pg in pages])
