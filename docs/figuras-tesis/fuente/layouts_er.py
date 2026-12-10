"""Hand-placed ER layouts (x, y of each card's top-left corner; multiples of 8)."""

ALL_ENUMS_ROWS = [
    ["enumTipoEvento", "enumMetrica", "enumClaveConfiguracion", "enumClase", "enumAlcanceMetrica"],
    ["enumTipoModelo", "enumTarea", "enumOrigenFlujo", "enumEstadoTrabajo", "enumTipoTrabajador", "enumEstadoUsuario",
     "enumSeveridad", "enumEstadoAlerta"],
]

# widths/heights filled in at import by build (see pack_enums)
from er_model import load, measure  # noqa: E402
from pathlib import Path  # noqa: E402

_t, _f, _e = load(Path(__file__).with_name("schema.json"))
measure(_t, _e)


def pack_rows(rows, x0, y0, gap=24):
    out, y = {}, y0
    for row in rows:
        x = x0
        for n in row:
            out[n] = (x, y)
            x += _e[n].w + gap
        y += max(_e[n].h for n in row) + gap
    return out


def bottom_of(rows, y0, gap=24):
    return y0 + sum(max(_e[n].h for n in row) + gap for row in rows) - gap


FULL_TABLES = {
    # acceso y auditoría
    "permiso": (64, 96), "perfilPermiso": (376, 96), "perfil": (680, 96),
    "sesion": (264, 384), "registroEvento": (264, 616), "usuario": (680, 384),
    # detección y triaje (contrato 5.0.0, 0012; el laboratorio se eliminó con la migración 0015)
    "alerta": (1160, 96), "alertaSolicitud": (1560, 96), "veredicto": (1560, 320),
    "notificacion": (1160, 512),
    # modelos y clasificación (+ reentrenamiento, 0013)
    "modelo": (64, 1016), "clasificacion": (432, 1016), "solicitud": (808, 1016),
    "metricaModelo": (64, 1496), "reentrenamiento": (432, 1432),
    # sistema
    "configuracion": (1160, 1240), "trabajador": (1560, 1240),
}
_EY = 1888
FULL_ENUMS = pack_rows(ALL_ENUMS_ROWS, 64, _EY)

PAGES = {
    "completo": dict(title="Completo", tables=FULL_TABLES, enums=FULL_ENUMS,
                     legend=(64, bottom_of(ALL_ENUMS_ROWS, _EY) + 56),
                     size=(2264, bottom_of(ALL_ENUMS_ROWS, _EY) + 56 + 72 + 48)),
}


def area_page(title, area, tables, enum_rows, ey, width, legend_y=None):
    en = pack_rows(enum_rows, 64, ey)
    ly = legend_y if legend_y is not None else bottom_of(enum_rows, ey) + 56
    return dict(title=title, tables=tables, enums=en, legend=(64, ly), size=(width, ly + 72 + 48), areas=[area])


PAGES["acceso"] = area_page(
    "Acceso y auditoría", "acceso",
    {"permiso": (64, 96), "perfilPermiso": (360, 96), "perfil": (648, 96),
     "sesion": (64, 344), "registroEvento": (64, 592), "usuario": (488, 344)},
    [["enumTipoEvento"], ["enumEstadoUsuario"]], 992, 992)
PAGES["modelos"] = area_page(
    "Modelos y clasificación", "modelos",
    {"modelo": (64, 96), "clasificacion": (440, 96), "solicitud": (824, 96), "usuario": (824, 560),
     "metricaModelo": (64, 600), "reentrenamiento": (440, 536)},
    [["enumMetrica", "enumClase", "enumAlcanceMetrica"],
     ["enumTipoModelo", "enumTarea", "enumOrigenFlujo", "enumEstadoTrabajo"]], 992, 1144)
PAGES["deteccion"] = area_page(
    "Detección y triaje", "deteccion",
    {"alerta": (64, 96), "alertaSolicitud": (440, 96), "veredicto": (440, 320),
     "notificacion": (64, 512), "solicitud": (824, 96), "usuario": (824, 320)},
    [["enumSeveridad", "enumEstadoAlerta", "enumClase"]], 752, 1128)
PAGES["sistema"] = dict(
    title="Sistema", tables={"configuracion": (64, 96), "trabajador": (64, 296)},
    enums={"enumClaveConfiguracion": (504, 96), "enumTipoTrabajador": (784, 96)},
    legend=(64, 528), size=(1048, 528 + 72 + 48), areas=["sistema"])
