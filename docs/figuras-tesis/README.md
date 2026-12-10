# Figuras de la tesis: modelo de datos y diagrama de clases

Generadas el 30/11/2026 desde el código y la base reales, no desde la documentación.
**Modelo de datos (ER) regenerado el 10/12/2026 después de la migración `0015`** (contrato 5.0.0):
sin las 5 tablas del laboratorio ni sus 2 tipos enumerados (`0015`); con el área **Detección y
triaje** (`alerta`, `alertaSolicitud`, `veredicto`, `notificacion`, de `0012`), `reentrenamiento`
en «Modelos y clasificación» (`0013`), las columnas de red de `solicitud`, `usuario.notificacionesUsuario`,
`modelo.idReentrenamiento` y `modelo.fechaActivacionModelo`, `alerta.fechaAnonimizacionAlerta`
(`0014`) y los tipos `enumSeveridad` y `enumEstadoAlerta`. La página «Laboratorio» se reemplazó por
«Detección y triaje»; las tarjetas de tipos enumerados se ensancharon un poco para que el título no
toque la etiqueta «ENUM». **El diagrama de clases (`diagrama-clases*`) todavía corresponde a
`0011`** (incluye las clases del laboratorio y no las de detección): falta regenerarlo.
**Regeneradas el 01/12/2026 después de la migración `0008`** (replanteo como plataforma de
experimentación: sin `alerta`, `comentarioAlerta` ni `retroalimentacion`; vista «Alertas» eliminada).
**Regeneradas el 03/12/2026 después de la migración `0011`** (`usuario`: `nombresUsuario` y `apellidosUsuario`, con sus `CHECK`, reemplazan a `nombreCompletoUsuario`; la clase `Usuario` expone `full_name()` y `name_missing()`; las tablas de «Modelos y clasificación» y los enums del ER completo, y los enums de la vista de acceso, bajaron 24 unidades). **Regeneradas otra vez el 02/12/2026 después de la migración `0010`** («Continuar con Google» y recorrido guiado: `usuario` suma `sujetoGoogleUsuario` (UQ) y `fechaRecorridoUsuario`, `hashContrasenaUsuario` pasa a admitir NULL y `enumTipoEvento` suma `inicio_sesion_google` y `vinculacion_google`; las tablas de «Modelos y clasificación» y los enums del ER completo bajaron 48 unidades más y los enums de la vista de acceso, 64). Antes, después de `0009` (autorregistro: `usuario`
suma `estadoUsuario`, `motivoRegistroUsuario` y `motivoRechazoUsuario` y aparece
`enumEstadoUsuario`; `entrenamiento` suma `nombreEntrenamiento`). Para que entraran las columnas
nuevas se bajaron 32 unidades las tablas de «Modelos y clasificación» y los enums del diagrama ER
completo, y en las vistas de acceso se agregó `enumEstadoUsuario`.

| Figura | Fuente |
|---|---|
| Modelo de datos (ER) | Catálogo de PostgreSQL (`pg_class`, `pg_attribute`, `pg_constraint`, `pg_index`, `pg_enum`) de una base PostgreSQL 16 descartable (misma imagen que el `docker compose`) migrada con Alembic hasta `0010` (la última migración): la base de la aplicación no se migró para no tocar sus datos. Consulta: `fuente/schema.sql`; volcado: `fuente/schema.json`. |
| Diagrama de clases | Introspección de los mappers de SQLAlchemy (`backend/app/db/models.py` y `enums.py`) en el entorno del backend: columnas, tipos de Python, relaciones, cascadas y métodos. Script: `fuente/introspect.py`; volcado: `fuente/domain.json`. Las restricciones únicas para las multiplicidades salen de `schema.json`. |

## Archivos

Cada `.drawio` es editable y tiene una página por vista: **Completo** y una por área. Modelo de datos (desde `0015`): Acceso y auditoría, Modelos y clasificación, Detección y triaje, Sistema; diagrama de clases (todavía `0011`): Acceso y auditoría, Modelos y clasificación, Laboratorio, Sistema. Cada página está exportada como SVG (fuentes embebidas) y PNG (3 px por unidad, 300 ppp; las páginas por área dan unos 400 ppp impresas al ancho de texto de una A4).

| Base | Vistas |
|---|---|
| `modelo-datos-oscuro` | `.drawio`, `.svg`/`.png` completo y `-acceso`, `-modelos`, `-deteccion`, `-sistema` |
| `modelo-datos-claro` | ídem (misma geometría, tarjetas blancas, para imprimir) |
| `diagrama-clases` | `.drawio`, `.svg`/`.png` completo y `-acceso`, `-modelos`, `-laboratorio`, `-sistema` (de `0011`) |

El diagrama completo sirve de panorama: impreso en una A4 la letra queda por debajo de 4 pt. Para el texto de la tesis conviene usar las vistas por área.

## Contenido

**Modelo de datos (después de `0015`):** 17 tablas (se excluye `alembic_version`, que es de Alembic), 147 columnas, 17 claves primarias, 17 claves foráneas (17 conectores), 17 restricciones `UNIQUE` (14 de una columna, marcadas `UQ`; 3 compuestas, al pie de cada tabla), 2 índices únicos (parcial `uq_modelo_activo`, por expresión `uq_perfil_nombrePerfil_lower`, también al pie) y 13 tipos enumerados con sus 110 valores. Las cifras coinciden por casualidad en tablas y columnas con las de `0011`: `0012`–`0014` sumaron 5 tablas y `0015` quitó otras 5.

- Íconos: llave = PK; eslabón = FK; rombo lleno = `NOT NULL`; rombo vacío = admite `NULL`; `UQ` = única.
- Áreas (desde `0015`): Acceso y auditoría, Modelos y clasificación, Detección y triaje y **Sistema** (`configuracion` y `trabajador`, que no tienen claves foráneas ni pertenecen a ninguna de las otras tres). `notificacion` tampoco tiene claves foráneas, pero va en Detección y triaje porque registra los resúmenes de alertas.
- Vistas por área: las tablas de otra área a las que apunta una FK aparecen como tarjeta de referencia (borde punteado, solo la PK y el área donde está completa).

**Diagrama de clases:** 17 clases, 13 enumeraciones y 35 relaciones: 10 asociaciones, 3 composiciones, 2 agregaciones, 1 asociación con clase de asociación (`PerfilPermiso`) y 19 dependencias.

Reglas de derivación (todas automáticas):

| Elemento | Regla |
|---|---|
| Clase | Nombre de la tabla en PascalCase (la clase de Python, en inglés, figura en `fuente/domain.json`). |
| Atributos | Columnas mapeadas, `- nombreColumna: tipo de Python`; `[0..1]` si admite nulo, `{id}` en la PK. Las FK no se repiten como atributos: son las asociaciones. |
| Operaciones | Ninguna clase del modelo define métodos propios (el único `__init__` es el constructor que genera SQLAlchemy), así que el compartimento de operaciones queda vacío. Las operaciones del dominio están en la capa de servicios: `funciones-servicio.md`. |
| Composición (rombo lleno) | La parte se borra con el todo: `cascade="all, delete-orphan"` en el ORM o `ON DELETE CASCADE` en la FK. `Usuario`–`Sesion`, `Modelo`–`MetricaModelo`, `Solicitud`–`Clasificacion` (las dos condiciones). |
| Agregación (rombo vacío) | El todo mapea la colección de partes (`relationship` con lista) sin borrado en cascada (FK `RESTRICT`): `ConjuntoDatos.classes`, `Entrenamiento.models`. |
| Asociación | Cualquier otra FK. |
| Clase de asociación | `perfilPermiso` entre `Perfil` y `Permiso` (0..* a 0..*). Además, `Perfil.permission_links` tiene `delete-orphan` y la FK `idPerfil` es `CASCADE`: los vínculos se borran con el perfil, como corresponde a una clase de asociación. |
| Dependencia (flecha punteada) | La clase tiene un atributo del tipo enumerado. |
| Multiplicidad | Lado del todo: `1` si la FK es `NOT NULL`, `0..1` si admite nulo. Lado de la parte: `0..1` si la FK es `UNIQUE`; `0..n` si es única junto con un enum de n valores (`ModeloEntrenado`: `0..4`, uno por algoritmo); si no, `0..*`. |

No se dibujan los enums de Python que no se guardan en la base: `Permission` (códigos de la tabla `permiso`).

## Diferencias con `docs/db-schema.md`

Se informan, no se corrigieron.

1. **Tipo de `clasificacion.estadoClasificacion`.** La base usa `enumEstadoTrabajo`. La tabla 3.9, la sección 2, los ejemplos de las secciones 1 y 1.1 y el diagrama de la sección 5 siguen diciendo `enumEstadoClasificacion`. La sección 9 documenta el cambio de nombre, pero no se actualizaron las secciones anteriores.
2. **Falta `usuario.debeCambiarContrasenaUsuario` en la tabla 3.4.** La columna existe (boolean, NOT NULL, `false` por defecto, migración `0006`) y solo se describe en la sección 20.
3. **Diagrama ER de la sección 5 (que la sección 15 reutiliza para la parte I):** a `usuario` le faltan 6 columnas (más las 3 de `0009` y las 2 de `0010`, que la sección 15 nombra en el texto): `correoUsuario`, `hashTokenRecuperacionUsuario`, `hashCodigoRecuperacionUsuario`, `fechaVencimientoRecuperacionUsuario`, `intentosRecuperacionUsuario` y `debeCambiarContrasenaUsuario`.
4. ~~**Encabezado del documento**~~ (corregido el 01/12: ahora dice contrato 3.0.0 y migración `0008`).
5. **Nombres de índices.** La convención fija `ix_<tabla>_<columnas>` para los índices y `uq_` para las restricciones únicas. Los dos índices únicos se llaman `uq_modelo_activo` y `uq_perfil_nombrePerfil_lower`: llevan prefijo `uq_` aunque no son restricciones. El segundo, además, no aparece por nombre en el documento. Otros 13 índices usan nombres abreviados en lugar de las columnas (p. ej., `ix_clasificacion_cola`, `ix_modelo_condicion`, `ix_registroEvento_tipo_fecha`). Doce figuran con ese nombre en el documento, así que son desvíos documentados. `ix_clasificacionConjunto_cola` se describe en 11.5 («igual que `entrenamiento`»), pero sin nombre.
6. **Multiplicidad `solicitud`–`clasificacion`:** el diagrama del documento la marca 1..* (`||--|{`). La base admite una solicitud sin clasificaciones (0..*), y así se dibujó. El 1..* lo garantiza el servicio, no el esquema.

Lo demás coincide (revisado el 30/11 sobre `0007`; las cifras se volvieron a contar el 01/12 sobre `0008` y el 02/12 sobre `0009` y `0010`, y el 03/12 sobre `0011`). Las tablas, columnas y tipos cumplen la convención de la sección 1 (nombres de tabla, PK `id<Tabla>`, FK con el nombre de la PK referenciada, demás columnas terminadas en el nombre de la tabla, fechas `timestamptz` con prefijo `fecha`, prefijo `enum`). Las PK se llaman `pk_<tabla>`, las FK `fk_<tabla>_<columna>` y las restricciones únicas `uq_<tabla>_<columnas>`. La única excepción es `uq_metricaModelo_clave`, que el documento declara como nombre corto explícito. Las `CHECK` siguen `ck_<tabla>_<regla>`. Coinciden también los tipos, la nulabilidad y el `ON DELETE` de cada FK. Todos los valores de los enums aparecen en el documento (los agregados después de la sección 2 están en las secciones 9, 19, 20, 21, 22, 23 y 24).

## Cómo regenerarlas

Requiere una base PostgreSQL 16 migrada hasta la última migración (el 10/12, la base descartable del perfil `test`, proyecto `risqit-fig`; el 02/12 se usó un contenedor `postgres:16-alpine` descartable, sin tocar la base de la aplicación) y las fuentes Inter y Arimo (OFL) en una carpeta. Los scripts no forman parte de la aplicación.

```bash
cd docs/figuras-tesis/fuente
docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atq' < schema.sql > schema.json
(cd ../../../backend && uv run python ../docs/figuras-tesis/fuente/introspect.py) > domain.json
export FIG_FONTS=/ruta/a/fuentes   # inter-{400,500,600,700}.ttf, arimo-{400,700}[-italic].ttf
uv run --no-project --python 3.12 --with cairosvg --with pillow python build_er.py ..
uv run --no-project --python 3.12 --with cairosvg --with pillow python build_uml.py ..
```

La disposición de las tarjetas está fijada a mano en `layouts_er.py` y `build_uml.py`. Las conexiones las traza un enrutador ortogonal (A* sobre una grilla de 8 px, con penalización por quiebres, superposiciones y cruces). En el `.drawio` los conectores quedan con sus puntos de quiebre fijos: si se mueve una tabla, conviene reacomodar los quiebres a mano (o aplicar *Estilo de conector → Ortogonal*).

## Figura 12: mapa de calor de F1 macro (tarea binaria)

`figura-12-mapa-calor.png` (300 ppp, 16 cm de ancho) y `.svg`. F1 macro en el conjunto de prueba común, media de las 5 repeticiones, por tamaño de la submuestra y proporción de ataque, para los cuatro modelos con una misma escala. Se lee de `runs/<condición>/r<k>/<modelo>/result.json` (comparación principal: grilla extendida para QSVC y SVM); no se reentrena nada. Las 80 celdas coinciden con `results/fig_7_4_mapa_calor_f1.csv`.

```bash
FIG_FONTS=/ruta/a/fuentes uv run --no-project --python 3.12 --with matplotlib --with numpy \
    python docs/figuras-tesis/fuente/figura_12_mapa_calor.py
```

Fuente: Times New Roman si está instalada; si no, Tinos (`tinos-{400,700}.ttf` en `FIG_FONTS`, mismas métricas). El SVG deja el texto como texto, con Times New Roman primero.
