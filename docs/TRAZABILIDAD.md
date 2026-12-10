# Trazabilidad de requisitos → pruebas

**Fecha:** 24/11/2026, actualizada el 01/12/2026 (replanteo como plataforma de experimentación,
contrato 3.0.0: sección 3f) y el 02/12/2026 (autorregistro y nombre de los entrenamientos,
contrato 3.1.0: sección 3g; «Continuar con Google» y recorrido guiado, contrato 3.2.0: sección 3h) y
el 03/12/2026 (identificadores alineados con los **24 requisitos funcionales del capítulo 5 de la
tesis**: sección 0) · Cada requisito funcional (RF) y no funcional (RNF) de la
especificación, y cada requisito del alcance ampliado del 23/11 (incremento 6B y contrato 2.1.0),
con la prueba que lo verifica. Los requisitos **retirados** el 01/12 quedan tachados con el motivo
y sin pruebas (sus pruebas se eliminaron con la funcionalidad). Todos los datos de prueba son sintéticos salvo donde se indica "artefactos reales"
(`make smoke-real` y `make e2e`, que leen los modelos del experimento sin modificarlos).

Ubicación de las pruebas:

| Prefijo | Suite | Cómo se corre |
|---|---|---|
| `exp/` | `experiment/tests/` (pytest) | `make test-exp` |
| `srv/` | `backend/tests/` (pytest, Postgres efímero en Docker) | `make test-backend` |
| `ui/` | `frontend/src/test/` (Vitest) | `make test-frontend` |
| `e2e/` | `frontend/e2e/tests/` (Playwright: Chromium, Firefox y Edge) | `make e2e` |
| `smoke` | `backend/scripts/smoke_real.py` (artefactos reales, base descartable) | `make smoke-real` |
| `rnf05` | `scripts/clean_clone_check.sh` | manual (ver sección 4) |

Los números entre paréntesis son funciones de prueba; las parametrizadas cuentan como más casos en
el total de cada suite.

---

## 0. Los 26 requisitos funcionales de la tesis (capítulo 5)

Lista vigente desde el 10/12/2026 (contrato 5.0.0, migraciones `0012` a `0015`), con su prioridad
MoSCoW. Las filas de las secciones 1 a 3k empiezan con el requisito al que pertenecen; las que no
corresponden a ningún RF dicen **Soporte** (esquema, migraciones y contrato), **Interfaz**
(aspectos comunes a todas las pantallas) o el RNF que verifican; las del módulo experimental,
**Módulo experimental** (sección 1).

| Grupo | Requisito | Prioridad | Filas |
|---|---|---|---|
| Acceso y cuentas | **RF-AUT-01** Inicio y cierre de sesión (bloqueo, cambio obligatorio de contraseña, cierre, inactividad) | Must | 1; 3d; 3e |
| | **RF-AUT-02** Gestión de perfiles y permisos (catálogo fijo de 11 permisos; perfiles Administrador, Analista y Auditor, editables) | Must | 1; 3c; 3f; 3j |
| | **RF-AUT-03** Recuperación de contraseña | Should | 3c |
| | **RF-USR-01** Gestión de usuarios (solo el administrador crea cuentas; edición, activación, restablecimiento, desbloqueo, sin escalada de privilegios) | Must | 1; 3b; 3c; 3d; 3e; 3j |
| | **RF-USR-02** Gestión de la cuenta propia (incluye las notificaciones por correo) | Should | 3b; 3c; 3e; 3j |
| | **RF-AUD-01** Registro y consulta de auditoría | Must | 1 |
| Detección de intrusiones | **RF-SEN-01** Sensor de tráfico simulado | Must | 3j |
| | **RF-DET-01** Detección con los 3 modelos multiclase, severidad y agrupación | Must | 3j |
| | **RF-TRI-01** Triaje de alertas con veredicto | Must | 3j |
| | **RF-NOT-01** Notificaciones por correo | Must | 3j |
| | **RF-SOC-01** Panel de operaciones | Must | 3j |
| Evaluación de modelos | **RF-TAB-01** Resultados del experimento de referencia (también en un clon limpio sin artefactos, verificado con RNF-05) | Must | 1; 3d |
| | **RF-TAB-02** Curvas de desempeño (F1 vs. tamaño, vs. proporción, mapa de calor) | Should | 1 |
| | **RF-TAB-03** Importancia de atributos | Could | 1 |
| | **RF-EVO-01** Evolución de las versiones de los modelos y reversión | Should | 3k |
| | **RF-VIV-01** Evaluación en vivo precuencial (simulación) | Could | 3k |
| Modelos | **RF-CFG-01** Configuración del modelo activo | Must | 1; 3c; 3e |
| | **RF-REE-01** Reentrenamiento con los veredictos | Should | 3k |
| Análisis | **RF-CLA-01** Clasificación interactiva de un flujo | Must | 1; 3c; 3e |
| | **RF-CLA-02** Clasificación por lotes | Should | 1; 3e |
| | **RF-HIS-01** Historial de clasificaciones | Must | 1; 3b |
| | **RF-REP-01** Exportación de reportes (CSV y PDF) | Should | 2; 3c |
| Administración | **RF-CFG-02** Parámetros del sistema (simulación, agrupación, notificaciones, retención, lotes, QSVC, prueba de correo) | Should | 1; 3c; 3f; 3j; 3k |
| | **RF-MON-01** Estado del sistema | Could | 2; 3e |
| | **RF-RET-01** Retención de alertas | Could | 3k |
| Ayuda | **RF-AYU-01** Ayuda y recorrido guiado por perfil | Should | 3h; 3j |

**Totales:** 26 requisitos: 13 Must, 9 Should y 4 Could.

**Retirados o cubiertos por otros requisitos:**

| Requisito | Situación |
|---|---|
| RF-PER-01 (perfiles Administrador / Analista / Auditor; solo el administrador crea cuentas) | Cubierto por **RF-AUT-02** y **RF-USR-01** (09/12); no es un requisito aparte |
| RF-LAB-00 (retiro del laboratorio) | Decisión de alcance del 09/12, no un requisito funcional; tablas eliminadas por `0015` (10/12) |
| RF-LAB-01 a RF-LAB-04 (conjuntos, entrenamientos, comparación, organización) | Retirados el 09/12 con el laboratorio |
| RF-TAB-04 (elección de experimento) | Retirado el 09/12 con el laboratorio: queda solo el experimento de referencia |
| RF-AUT-04 (registro con aprobación) y RF-AUT-05 (Google) | Retirados el 09/12: solo el administrador crea cuentas |
| RF-ALE-01, RF-ALE-02 y RF-SIM-01 | Retirados el 01/12 (sección 2); las alertas y el sensor volvieron el 09/12 como RF-DET-01, RF-TRI-01 y RF-SEN-01 |

**Cambios de identificadores:** la ayuda y el recorrido guiado reescritos por perfil (09/12) siguen
siendo **RF-AYU-01**, el requisito de la guía de uso del 02/12 (sección 3h). Antes del 03/12: RF-LAB-05 (cupo) quedó dentro de RF-LAB-02; RF-REF-01 (resultados de
referencia sin artefactos) quedó dentro de **RNF-05**; RF-LAB-06 pasó a ser RF-LAB-04. Los
requisitos del módulo experimental (RF-EXP-01 a RF-EXP-03) no están entre los del capítulo 5:
verifican el experimento que la aplicación expone.

---

## 1. Requisitos de la especificación

### Módulo experimental

Requisitos del módulo experimental (`experiment/`), fuera de los 24 RF del capítulo 5.

| Requisito | Qué se verifica | Pruebas |
|---|---|---|
| **RF-EXP-01** Base experimental: unión y depuración de los 8 CSV, prueba común, particiones reproducibles | Cada regla de depuración con conteos exactos por clase y en el orden aprobado (P14–P16); `flow_id` antes de depurar; prueba de 10.000 con piso de 100 por familia, disjunta del pool y sin gemelos float32; dos corridas → mismas huellas; submuestras con cuotas por mayor resto; pliegues estratificados; condiciones inviables | `exp/test_prepare.py` (23 pruebas, p. ej. `test_each_rule_removes_the_exact_rows_per_class`, `test_two_runs_produce_identical_fingerprints`, `test_no_test_vector_appears_in_the_pool`); `exp/test_splits.py` (18, p. ej. `test_generate_splits_twice_gives_identical_fingerprints`, `test_condition_with_too_few_per_class_is_inviable`); `exp/test_config.py` |
| **RF-EXP-02** RF, XGBoost, QSVC simulado y SVM clásico (control) bajo el mismo protocolo | Pipeline ajustado solo con el pliegue de entrenamiento, salida en [0, π] con 8 componentes y recorte registrado; QSVC mínimo de punta a punta (2 qubits, 20 muestras); profundidad leída del circuito; flags de kernel concentrado y de no convergencia; criterio de convergencia de RF; rondas de XGBoost; grilla del SVM de control; reutilización de puntajes del kernel | `exp/test_pipeline.py` (10); `exp/test_models.py` (14, p. ej. `test_minimal_qsvc_end_to_end_2_qubits_20_samples`, `test_kernel_concentration_flag_forced`); `exp/test_kernel_ext.py` (11); `exp/test_metrics.py` (6) |
| **RF-EXP-03** Arnés reanudable y artefactos con manifiesto | Reanudación por (condición, repetición); falla de un modelo registrada sin frenar el resto; solo la repetición 0 exporta artefactos; manifiesto completo y huella del joblib; joblib alterado → falla la verificación; predicciones sobre toda la prueba; líneas de base; versiones idénticas en `experiment/` y `backend/` | `exp/test_harness.py` (17, p. ej. `test_rerun_skips_completed_units`, `test_manifest_is_complete_and_hash_verifies`, `test_tampered_joblib_fails_verification`); `exp/test_shared_versions.py` (5); `exp/test_reference.py` (4); `exp/test_colab_notebook.py` (3) |
| **Módulo experimental** · Estadística y exportación (capítulo 7) | Pruebas exactas contra SciPy o fuerza bruta (Wilcoxon, Friedman/Iman-Davenport, McNemar, TOST, Spearman, bootstrap, Bayes); `stats` y `report` de punta a punta sobre una grilla sintética | `exp/test_stats.py` (11); `exp/test_harness.py::test_stats_and_report_run_end_to_end_on_the_synthetic_grid` |

### Servicio e interfaz

| Requisito | Qué se verifica | Pruebas |
|---|---|---|
| **RF-AUT-01** Inicio y cierre de sesión (cambio obligatorio: sección 3d) | Cookie `HttpOnly; Secure; SameSite=Strict` firmada y solo el hash del token en la base; cookie alterada rechazada; vencimiento a los 30 min de inactividad; cierre de sesión que revoca en la base; 5 fallos → bloqueo de 15 min con mensaje genérico; política de contraseñas (12+, lista local, sin composición, Argon2id) | `srv/test_auth.py` (13); `srv/test_passwords.py` (7); `e2e/must.spec.ts`: "inicio de sesión fallido…", "sin sesión, cualquier pantalla redirige…", "cerrar sesión revoca la sesión" |
| **RF-AUT-02** Gestión de perfiles y permisos *(modificado el 01/12: perfiles Administrador, Investigador y Lector)* | Catálogo fijo de 13 permisos; toda ruta con una única guarda; cada ruta con los permisos aprobados; 403 auditado; Lector de solo lectura (sin auditoría, historial, clasificación ni entrenamiento); perfiles configurables con la salvaguarda del último gestor (también con concurrencia real y como red de seguridad en la base); barra lateral exacta por perfil; el Lector no ve controles de modificación ni conjuntos de datos | `srv/test_authorization.py` (10, p. ej. `test_reader_is_read_only`); `srv/test_profiles.py` (perfiles: `test_create_edit_and_deactivate_a_profile_with_audit`, `test_permission_catalog_is_listed`, las 7 de la salvaguarda del último gestor `test_guard_…` y `test_database_backstop_under_concurrency`); `srv/test_migration.py::test_seeds_match_p29`; `ui/nav.test.tsx` (8); `ui/screens.test.tsx` ("replanteo 01/12: sin veredictos y Lector de solo lectura", 3); `e2e/must.spec.ts`: "administrador: barra completa…", "lector: solo lectura…"; `e2e/extended.spec.ts`: "lector: solo lectura de experimentos…" |
| **RF-USR-01** Gestión de usuarios (antes parte de RF-AUT-02) | Alta, edición, activación y desactivación, cambio de perfil sin escalada de privilegios, todo auditado (restablecimiento: 3d; desbloqueo: 3e; correo: 3c y 3d) | `srv/test_profiles.py::test_create_user_validates_and_audits`, `::test_admin_password_reset_unlocks_and_revokes`, `::test_user_manager_cannot_escalate_privileges`; `ui/round.test.tsx` (usuarios); `e2e/must.spec.ts` ("administrador: … usuarios …"); `e2e/round.spec.ts` («usuarios: panel de alta…») |
| **RF-AUD-01** Registro y consulta de auditoría (antes parte de RF-AUT-02) | Auditoría de solo agregado (la base rechaza modificaciones y borrados) y filtrable; consulta desde la interfaz y la línea de comandos; solo con «ver auditoría» | `srv/test_migration.py::test_audit_log_is_append_only`; `srv/test_cli_audit.py` (3); `srv/test_authorization.py::test_reader_is_read_only`; `e2e/must.spec.ts` ("administrador: … auditoría") |
| **RF-TAB-01** Panel de resultados: filtros, tabla de modelos, matriz de confusión y métricas por clase (sin artefactos en un clon limpio: RNF-05) | Resumen por condición (prueba, CV y 5 repeticiones), detalle por modelo con matriz, métricas por clase, recall por familia, curva PR y parámetros de entrenamiento del manifiesto | `srv/test_registry.py::test_metrics_summary`, `::test_metric_detail_and_importance`, `::test_models_list_and_detail`; `e2e/must.spec.ts`: "panel: tabla de modelos, matriz de confusión y métricas por clase" |
| **RF-TAB-02** Curvas de desempeño: F1 macro vs. tamaño y vs. proporción, y mapa de calor (Should) | Servicio `GET /api/metrics/curves`; dos gráficos en el Panel (media ± desvío de las 5 repeticiones, con vista de tabla), en las dos tareas; mapa de calor tamaño × proporción por modelo, solo en la binaria, con una escala común | `srv/test_registry.py::test_metrics_grid_curves_conditions`; `e2e/must.spec.ts` ("panel: curvas de F1 macro, mapa de calor (binaria) e importancia…") |
| **RF-TAB-03** Importancia de atributos por permutación (Could) | Barras horizontales del top 15 con desvío y la aclaración sobre atributos correlacionados, solo para RF y XGBoost (en QSVC y SVM se explica que no corresponde) | `exp/test_pilot_importance.py::test_permutation_importance_reports_every_raw_feature`; `srv/test_registry.py::test_metric_detail_and_importance`; `e2e/must.spec.ts` (mismo test: 15 filas, sin importancia para el QSVC, sin mapa en la multiclase) |
| **RF-CFG-01** Configuración del modelo activo | Cambio atómico base + memoria; con un artefacto alterado no cambia nada; solo quien tiene "modificar configuración" | `srv/test_registry.py::test_switch_active_model_updates_db_and_memory`, `::test_switch_is_atomic_when_the_database_write_fails`, `::test_switch_to_a_tampered_artifact_changes_nothing`, `::test_only_configurers_can_switch_or_scan`; `e2e/must.spec.ts` ("administrador: … modelos …") |
| **RF-CFG-02** Parámetros del sistema (antes parte de RF-CFG-01) | Límites de cada parámetro (lotes, QSVC, conjuntos, retención, cupo de entrenamientos, modo de registro); solo quien tiene "modificar configuración"; cada cambio auditado (prueba de correo: 3c; cupo: 3f; modo de registro: 3g) | `srv/test_registry.py::test_settings`; `srv/test_authorization.py::test_every_setting_has_bounds`; `e2e/must.spec.ts` ("administrador: … configuración …") |
| **RF-CLA-01** Clasificación interactiva de un flujo: flujo de prueba y registro manual | Flujo de prueba con las predicciones precalculadas y la etiqueta real; registro manual: RF y XGBoost al instante, QSVC `pendiente`; la validación nombra cada atributo con su problema; con o sin encabezado; polling del QSVC hasta que responde | `srv/test_classification.py` (`test_classify_test_flow_returns_stored_predictions_and_true_label`, `test_manual_row_classic_now_qsvc_pending`, `test_manual_row_validation_names_each_attribute`, `test_manual_row_with_header_in_any_order`); `ui/screens.test.tsx` ("clasificación manual: la validación indica qué atributo falla", "clasificar un flujo de prueba…", "el margen de decisión aclara…"); `e2e/must.spec.ts` ("clasificar un flujo de prueba: … QSVC del trabajador", "registro manual: la validación…"); `smoke` (QSVC del trabajador idéntico al experimento en 100 flujos reales) |
| **RF-CLA-02** Clasificación por lotes: lote CSV (Should) | Tamaño máximo → 413; filas inválidas informadas; resumen por modelo y clase; tope configurable de filas para el QSVC; pestaña "Lote CSV" con los límites visibles | `srv/test_classification.py::test_batch_classification`, `::test_batch_limits_and_header`; `smoke` (lote de 100 flujos reales) |
| **RF-HIS-01** Historial de clasificaciones, filtrable y paginado *(modificado el 01/12: cada usuario ve sus solicitudes; todas con «ver todos los experimentos»; sin veredictos)* | Filtros por período, modelo, origen y clase; paginación; desacuerdos marcados y resaltados; exportación CSV; solo las solicitudes propias | `srv/test_classification.py::test_history_filters_pagination_and_disagreement`, `::test_history_requires_permission`; `ui/screens.test.tsx` (historial con desacuerdo); `e2e/must.spec.ts` ("historial: la clasificación aparece con su detalle y exportación") |
| **RNF-01** Seguridad | Argon2id, sesiones, bloqueo, `Origin` en métodos que modifican (ajeno o ausente → 403 auditado), mensajes genéricos, encabezados de seguridad de nginx (CSP, HSTS, nosniff, frame-ancestors) y redirección HTTP → HTTPS; la interfaz funciona sin violaciones de la CSP | `srv/test_auth.py`; `srv/test_passwords.py`; `srv/test_authorization.py::test_foreign_or_missing_origin_is_rejected_and_audited`; `e2e/headers.spec.ts` (7: encabezados en la SPA, la API y los errores, sin violaciones de CSP, HTTP → HTTPS) |
| **RNF-02** Integridad de los artefactos | SHA-256 verificado **antes** de `joblib.load` (registro, API y trabajador); artefacto alterado → rechazado y auditado; los archivos del laboratorio también se verifican antes de leerse | `srv/test_registry.py::test_tampered_or_invalid_artifacts_are_rejected_and_audited`, `::test_hash_is_checked_before_every_load_and_joblib_is_never_reached`; `srv/test_worker.py::test_worker_verifies_the_artifact_hash`; `srv/test_lab_training.py::test_jobs_verify_files_before_reading` |
| **RNF-03** Clasificación clásica en menos de 2 s | Tiempo de respuesta del registro manual con RF y XGBoost | `srv/test_classification.py::test_manual_row_classic_now_qsvc_pending` (`assert elapsed < 2.0`); `smoke` (artefactos reales) |
| **RNF-04** Una falla del trabajador nunca afecta los resultados clásicos | Falla inducida 3 veces → QSVC `fallido`, RF y XGBoost intactos; tiempo límite de 60 s mata el subproceso y reencola; recuperación al arrancar; dos trabajadores nunca toman la misma tarea | `srv/test_worker.py` (11, p. ej. `test_worker_failure_never_affects_classical_results`, `test_timeout_kills_the_child_and_requeues`, `test_two_workers_never_take_the_same_job`, `test_recovery_on_startup`) |
| **RNF-05** Un clon limpio se levanta con `docker compose up --build` (reproducibilidad) | Clon del repositorio remoto, `.env` desde `.env.example`, certificado, artefactos copiados, pila completa, inicio de sesión, modelos registrados y cargados, encabezados. **Sin artefactos** (antes RF-REF-01, 01/12): el experimento de referencia se ve igual con los resultados versionados en `results/referencia/`; los modelos «solo resultados» no clasifican y lo dicen; al llegar el artefacto se verifica contra el manifiesto registrado | `rnf05` (sección 4); `srv/test_startup_selfcheck.py::test_fresh_clone_shows_the_reference_experiment_without_artifacts`, `::test_a_tampered_artifact_never_upgrades_a_results_only_model`; `srv/test_registry.py::test_scan_route` |
| **RNF-06** Interfaz en español con estados de carga y error visibles | Todas las pantallas en español; cada consulta muestra "Cargando…" o el error; las validaciones dicen qué falla | `ui/screens.test.tsx`; `e2e/*` (todas las aserciones de texto son en español) |
| **RNF-07** Funciones Must en Chromium, Firefox y Edge | La suite `e2e` completa corre en los tres navegadores (Edge para Linux instalado en la imagen de Playwright, P13) | `e2e/must.spec.ts`, `e2e/extended.spec.ts`, `e2e/headers.spec.ts` × 3 navegadores |

---

## 2. Alcance ampliado del 23/11 (incremento 6B)

| Requisito | Pruebas |
|---|---|
| **Soporte** · Esquema ampliado (20 tablas hasta `0007`, **17 desde `0008`**; convención de nombres, enums, semillas, ida y vuelta de las migraciones) | `srv/test_migration.py` (13) |
| **RF-LAB-01** · Límites visibles antes de subir un conjunto | `srv/test_lab_api.py::test_limits_are_published`; `ui/screens.test.tsx` ("confirmar un conjunto…": límites antes de elegir el archivo); `e2e/extended.spec.ts` ("laboratorio: límites…") |
| **RF-LAB-01** · Análisis previo sin persistir nada: separador, codificación, CSV malformado, columnas usadas y excluidas con motivo, limpieza con conteos, tarea, qubits, submuestreo, estimación, checklist | `srv/test_lab_analysis.py` (19, p. ej. `test_cleaning_rules_with_exact_counts`, `test_unreadable_files_fail_with_a_reason`, `test_nothing_is_written`); `srv/test_lab_api.py::test_dry_run_persists_nothing` |
| **RF-LAB-01** · Confirmación con la misma huella; el navegador reenvía el mismo archivo; confirmar solo si el checklist pasa entero | `srv/test_lab_api.py::test_confirm_requires_the_same_file`, `::test_confirm_with_failing_checklist_stores_nothing`; `ui/screens.test.tsx` ("checklist ok=false → botón deshabilitado", "confirmar reenvía el mismo archivo con la huella del análisis") |
| **RF-LAB-01** · Seguridad de las subidas: tamaño (413), CSV malformado, inyección de fórmulas, path traversal | `srv/test_lab_api.py::test_upload_size_limits`, `::test_lab_paths_cannot_escape_the_volume`, `::test_names_from_users_never_build_paths`; `srv/test_lab_analysis.py::test_unreadable_files_fail_with_a_reason`; `srv/test_csv_safety.py::test_csv_cells_are_safe` (× 13), `::test_csv_writer_protects_headers_and_rows` |
| **RF-LAB-02** · Entrenamiento idéntico al experimento (mismos pliegues, pipeline, grillas y regla de selección) en el servicio `trainer`; un trabajo a la vez; tiempo máximo; intentos; recuperación | `srv/test_lab_training.py` (8, p. ej. `test_training_equals_calling_the_experiment_directly`, `test_training_failure_retries_then_fails_without_side_effects`, `test_one_job_at_a_time_and_recovery`); `smoke` (entrenamiento de 300 filas sintéticas); `e2e/extended.spec.ts` ("laboratorio: … entrenamiento y comparación") |
| **RF-LAB-03** · Clasificación de conjuntos y comparación en pantalla partida (métricas iguales a scikit-learn; atributos faltantes → rechazo) | `srv/test_lab_training.py::test_train_classify_compare_and_delete`, `::test_classification_needs_the_training_attributes`; `e2e/extended.spec.ts` |
| ~~**RF-ALE-01** Alertas: creación, severidad calculada, QSVC tardío, una por solicitud, transiciones, asignación, comentarios, exportación~~ | **Retirado el 01/12** (sección 3f): RisQit no es un IDS operativo. Tablas `alerta` y `comentarioAlerta` eliminadas (`0008`). Que las rutas ya no existen: `e2e/extended.spec.ts` ("sin alertas ni simulación…"); `srv/test_migration.py::test_0008_…` |
| ~~**RF-ALE-02** Retroalimentación (veredicto) desde el historial y al cerrar una alerta; exportación que se puede volver a subir~~ | **Retirado el 01/12** (sección 3f). Tabla `retroalimentacion` eliminada (`0008`). Que no queden controles ni exportación: `ui/screens.test.tsx` ("historial: sin veredicto ni exportación de retroalimentación"); `e2e/must.spec.ts` ("historial: … exportación", sin «Retroalimentación») |
| ~~**RF-SIM-01** Simulación en vivo: tasa respetada, una a la vez, detener en ≤ 1 s, feed~~ | **Retirado el 01/12** (sección 3f). Configuración `simulacion_tasa_maxima` eliminada; las solicitudes viejas quedan en el historial. `e2e/extended.spec.ts` ("sin alertas ni simulación…"); `e2e/must.spec.ts` (Configuración sin `simulacion_tasa_maxima`) |
| **RF-MON-01** · Estado del sistema: colas, latidos, modelos, tiempos | `srv/test_monitoring.py::test_system_status`; `e2e/extended.spec.ts` ("estado del sistema: …") |
| **RF-REP-01** · Reportes CSV y vista imprimible | `srv/test_exports_testset.py::test_every_export_in_both_formats_is_audited`; `e2e/must.spec.ts` (descarga del historial); `e2e/extended.spec.ts` ("vista imprimible: el CSS de impresión oculta la navegación") |
| **RF-LAB-01** · Ley 25.326: detección de datos personales por nombre y por valores, exclusión por defecto, seudonimización HMAC-SHA256, el crudo nunca se guarda, retención y purga, eliminación con linaje | `srv/test_lab_analysis.py::test_personal_data_detection`, `::test_personal_columns_are_excluded_by_default_and_pseudonymized_on_request`, `::test_pseudonymization_rules`; `srv/test_lab_api.py::test_confirm_stores_only_the_processed_table`, `::test_retention_purge`, `::test_retention_days_are_fixed_at_upload`, `::test_delete_keeps_the_record_and_only_owner_or_admin` |

## 3. Cambios de los contratos 2.1.0 y 2.2.0 (23/11)

| Requisito | Pruebas |
|---|---|
| **RF-LAB-01** · Columnas de puertos excluidas por defecto con el motivo "Atajo: identifica el servicio, no el comportamiento"; **inclusión a pedido por columna (2.2.0)** con advertencia visible, registrada en la ficha y auditada | `srv/test_lab_analysis.py::test_port_names_are_detected` (14 nombres), `::test_non_port_names_are_not_detected`, `::test_port_columns_are_excluded_with_the_shortcut_reason`, `::test_port_columns_are_flagged_and_excluded_by_default`, `::test_analyst_can_opt_back_in_per_port_column_with_a_warning`, `::test_only_detected_port_columns_can_be_kept`; `srv/test_lab_api.py::test_port_opt_in_is_recorded_in_the_dataset_record_and_audited`; `ui/screens.test.tsx` ("puertos: el analista puede volver a incluir…"); `e2e/extended.spec.ts` (excluida → incluida → advertencia en la ficha) |
| **RF-LAB-01** · Cada usuario ve solo sus conjuntos, con sus entrenamientos y clasificaciones; `ver_todos_los_conjuntos` para el Administrador (el Auditor lo tenía hasta `0008`); eliminación solo del dueño o un administrador | `srv/test_lab_api.py::test_analysts_see_only_their_own_datasets_trainings_and_classifications`, `::test_view_all_is_seeded_as_in_the_replanteo`, `::test_delete_keeps_the_record_and_only_owner_or_admin`; `srv/test_migration.py::test_0003_round_trip_keeps_edited_grants`, `::test_seeds_match_p29` |
| **Soporte** · El contrato del código coincide con `docs/openapi.json`, y los tipos de la interfaz con el contrato | `srv/test_contract.py::test_code_matches_the_frozen_contract`; `make lint` (`openapi-typescript --check`) |

## 3b. Cambios del contrato 2.3.0 (24/11) y del diseño

| Requisito | Pruebas |
|---|---|
| **RF-HIS-01** · Historial: filtro «Solo desacuerdos» en el servidor y conteos exactos de las 4 tarjetas para los filtros vigentes (QSVC pendientes entre las solicitudes visibles) | `srv/test_classification.py::test_history_disagreement_filter_and_exact_summary`; `ui/screens.test.tsx` («historial: las tarjetas usan los conteos exactos…»); `e2e/must.spec.ts` («historial: el filtro «Solo desacuerdos» se aplica en el servidor») |
| **RF-USR-01** · **RF-USR-02** · Nombre completo opcional, editable en Usuarios y en Mi cuenta, auditado, con restricción en la base | `srv/test_profiles.py::test_full_name_is_optional_editable_and_audited`; `srv/test_migration.py` (ida y vuelta hasta `0004`, convención de nombres); `ui/screens.test.tsx` («mi cuenta: guardar el nombre completo…»); `ui/nav.test.tsx` («el menú de usuario muestra el nombre completo…») |
| **Interfaz** · La barra lateral se contrae y se expande con el logo (nombre accesible, tooltip, teclado) | `ui/nav.test.tsx` («el logo de la barra la contrae al riel…»); `e2e/must.spec.ts` («el logo de la barra lateral la contrae al riel y la vuelve a expandir») × 3 navegadores |
| **RNF-05** · Arranque en frío a la primera (`make up`) | Imagen del servicio construida una sola vez (`migrate`); verificado con `make down && make up` dos veces y `scripts/clean_clone_check.sh` (sección 4) |

## 3c. Cambios del contrato 2.4.0 (24/11)

| Requisito | Pruebas |
|---|---|
| **RF-USR-01** · **RF-USR-02** · Correo del usuario: opcional, único sin distinguir mayúsculas, validado, en Usuarios y Mi cuenta, auditado | `srv/test_recovery_mail.py::test_email_is_required_on_create_unique_case_insensitive_and_audited`, `::test_own_email_in_my_account`; `srv/test_migration.py` (ida y vuelta hasta `0005`, convención de nombres); `ui/screens.test.tsx` («mi cuenta: guardar el nombre y el correo…») |
| **RF-AUT-03** · Recuperación: respuesta genérica, enlace + código de 6 dígitos, 30 min, un uso, 5 intentos, solo hashes, límites por cuenta e IP, sesiones revocadas, auditada | `srv/test_recovery_mail.py` (`test_recovery_answer_is_generic…`, `test_rate_limits_per_account_and_per_ip`, `test_reset_with_the_code_revokes_sessions_and_is_single_use`, `test_reset_with_the_link_clears_the_lockout`, `test_five_wrong_codes_invalidate_the_recovery`, `test_an_expired_recovery_is_rejected`); `ui/round.test.tsx`; `e2e/round.spec.ts` («recuperar la contraseña con el código del correo y después con el enlace», con Mailpit) × 3 navegadores |
| **RF-AUT-03** · **RF-CFG-02** · Envío fuera del pedido, con reintentos, errores SMTP en castellano, auditado; Mailpit en pruebas; «Probar envío de correo» | `srv/test_recovery_mail.py` (`test_test_email_button`, `test_a_failing_server_is_retried_and_explained_in_spanish`, `test_smtp_errors_are_explained_in_spanish`, `test_message_has_text_html_and_the_inline_logo`); `ui/round.test.tsx` («configuración: probar el envío…»); `e2e/round.spec.ts` («configuración: «Probar envío de correo»…») |
| **RF-CLA-01** · Conjunto de prueba montado de solo lectura y verificado contra los manifiestos; atributos del flujo *(la exportación de la retroalimentación con atributos se retiró el 01/12)* | `srv/test_exports_testset.py` (`test_fingerprint_is_the_experiments`, `test_flow_detail_shows_the_verified_attributes`, `test_a_test_set_that_does_not_match_the_manifests_is_not_shown` × 3) |
| **RF-CLA-01** · Clasificar: el clic abre el panel con los 3 modelos y la etiqueta real; «Modificar y reclasificar»; formulario por atributo | `ui/screens.test.tsx` (3 pruebas de clasificación); `e2e/must.spec.ts` («clasificar un flujo de prueba: panel…»); `e2e/round.spec.ts` («modificar y reclasificar…») |
| **RF-REP-01** · Exportaciones CSV (Excel en castellano) y PDF, auditadas | `srv/test_exports_testset.py` (`test_every_export_in_both_formats_is_audited`, `test_pdf_has_the_header_on_every_page_and_page_x_of_y`, `test_dashboard_summary_csv_is_readable`); `srv/test_csv_safety.py::test_csv_cells_are_safe`; `e2e/round.spec.ts` («exportar el historial en PDF») |
| **Interfaz** · Contraste WCAG AA en los dos temas (avisos, errores, matriz, mapa de calor) | `e2e/round.spec.ts` (axe-core, 4 pruebas); `ui/contrast.test.ts` |
| **RF-USR-01** · **RF-AUT-02** · **RF-CFG-01** · **RF-CFG-02** · Usuarios, Perfiles, Configuración y Modelos sin edición en la tabla (menú ⋯, panel lateral, confirmación) | `ui/round.test.tsx` (2 de usuarios); `e2e/round.spec.ts` («usuarios: panel de alta…») |
| **Interfaz** · Título de la pestaña «RisQit · <pantalla>»; recorrido de cada pantalla por perfil sin errores de consola, CSP ni pedidos | `e2e/round.spec.ts` («título de la pestaña…», «recorrido: …» × 3 perfiles) |

## 3d. Cambios del contrato 2.5.0 (24/11)

| Requisito | Pruebas |
|---|---|
| **RF-AUT-01** · **RF-USR-01** · Cambio obligatorio de contraseña: lo activa el alta o el restablecimiento por un administrador; no el restablecimiento por correo ni Mi cuenta; `create-admin` lo deja apagado | `srv/test_forced_password.py` (`test_created_user_must_change_and_the_change_clears_the_flag`, `test_admin_reset_sets_the_flag_again_and_my_account_change_does_not`, `test_email_recovery_never_sets_the_flag_and_clears_a_pending_one`, `test_cli_first_admin_chooses_their_own_password`); `srv/test_migration.py` (ida y vuelta hasta `0006`) |
| **RF-AUT-01** · Mientras está pendiente, toda ruta salvo `me`, `password` y `logout` responde 403 `cambio_contrasena_requerido`, auditado | `srv/test_authorization.py::test_pending_password_change_blocks_every_route_but_three` (recorre todas las rutas); `srv/test_forced_password.py::test_logout_is_allowed_while_the_change_is_pending` |
| **RF-AUT-01** · Pantalla «Elegí tu contraseña» sin navegación; cualquier pantalla lleva ahí; distinta de la actual; demás sesiones revocadas; `cambio_contrasena_obligatorio` | `ui/password.test.tsx` («con el cambio pendiente…»); `e2e/forced.spec.ts` («cambio obligatorio…», con axe-core) × 3 navegadores |
| **RF-USR-01** · Correo obligatorio al crear; «Sin correo» para los existentes; «Debe elegir contraseña» en Usuarios | `srv/test_profiles.py::test_create_user_validates_and_audits`; `srv/test_forced_password.py::test_users_list_shows_the_pending_change`; `ui/round.test.tsx` (usuarios); `e2e/forced.spec.ts` |
| **RF-AUT-01** · Lista de requisitos en vivo (ícono + texto, `aria-live`), lista de contraseñas comunes igual a la del servidor, medidor de seguridad, «Mostrar contraseña», botón deshabilitado hasta cumplir, en los 5 lugares | `ui/password.test.tsx` (4 pruebas, incluida la comparación de las dos listas); `ui/round.test.tsx` («restablecer con el enlace…»); `e2e/forced.spec.ts` («Mostrar contraseña…»); `e2e/round.spec.ts` (alta, recuperación, Mi cuenta) |
| **RF-USR-01** · 2.5.1: el administrador cambia el correo pero no lo borra (422); quien no tiene sigue editable con «Sin correo» | `srv/test_recovery_mail.py::test_administrator_changes_the_email_but_cannot_clear_it`; `ui/round.test.tsx` («el correo se puede cambiar pero no borrar…») |
| **RF-TAB-01** · Matriz de confusión: un decimal y cada fila suma 100,0 % (mayor resto); colores visibles en los dos temas | `ui/round.test.tsx` («porcentajes por fila…», «matriz de confusión binaria…»); `ui/contrast.test.ts` (4 pruebas); `e2e/round.spec.ts` (axe-core en el Panel) |

## 3e. Ronda de pruebas del 25/11 (contrato 2.6.0)

| Requisito | Pruebas |
|---|---|
| **RF-CFG-01** · **RF-MON-01** · Los modelos activos siempre cargan al iniciar; si no, el motivo en Modelos, Estado del sistema y los registros; un montaje vacío no se audita como manipulación; autocomprobación | `srv/test_startup_selfcheck.py` (7 pruebas); `srv/test_worker.py::test_active_qsvc_models_are_warmed`; `ui/startup.test.tsx` (3 pruebas); `make check` en `make up`, `make e2e` y `make smoke-real` |
| **RF-AUT-01** · Usuarios creados antes de `0006` que nunca ingresaron: cambio obligatorio | `srv/test_migration.py::test_0007_flags_admin_created_users_that_never_logged_in`; verificación con un inicio de sesión real (checkpoint `ronda-25-11.md`) |
| **RF-AUT-01** · Aviso de bloqueo tras un intento fallido; editar oculta el error | `ui/round2511.test.tsx` («inicio de sesión: el aviso de bloqueo…») |
| **RF-USR-01** · «Desbloquear» en Usuarios, auditado | `srv/test_round_25_11.py` (3 pruebas); `ui/round2511.test.tsx` («usuarios: Desbloquear…»); `srv/test_authorization.py` (mapa de permisos) |
| **Interfaz** · Menús ⋯ y Exportar como popover en un portal, hacia arriba si no hay lugar, teclado | `ui/round2511.test.tsx` (2 pruebas) |
| ~~RF-SIM-01~~ · ~~Tasa de la simulación: rótulo, campo y API con el máximo configurable (20 por defecto)~~ | **Retirado el 01/12** con RF-SIM-01 |
| **RF-LAB-01** · **RF-LAB-02** · **RF-LAB-03** · **RF-TAB-04** · **RF-CLA-01** · **RF-CLA-02** · El Investigador sembrado (antes Analista): clasifica (flujo, fila y lote), sube conjuntos, entrena, compara y ve el entrenamiento en el Panel *(sin simular desde el 01/12)* | `e2e/investigador.spec.ts` × 3 navegadores |
| **RF-USR-02** · 2.6.1: el usuario cambia su correo en Mi cuenta pero no lo borra (422) | `srv/test_recovery_mail.py::test_own_email_can_be_changed_but_not_cleared_in_my_account`; `ui/round2511.test.tsx` («mi cuenta: el correo propio…») |
| **RF-CLA-02** · Archivos de ejemplo y plantilla del lote | `ui/round2511.test.tsx` (2 pruebas: plantilla, ejemplo, copias idénticas); `e2e/investigador.spec.ts` (lote y fila manual) |

## 3f. Replanteo del 01/12 (contrato 3.0.0): plataforma de experimentación

Decisiones y motivos en `docs/decisiones-replanteo.md`; esquema en `docs/db-schema.md`, sección 22.

**Requisitos retirados:** RF-ALE-01 (alertas), RF-ALE-02 (retroalimentación / veredictos) y
RF-SIM-01 (simulación en vivo), más los ítems que dependían de ellos: la campana de alertas nuevas,
la exportación de alertas y de retroalimentación, el estado «Simulación en vivo» de Estado del
sistema y la tasa máxima de la simulación (ronda del 25/11). **Modificados:** RF-AUT-02 (perfiles
Investigador y Lector, permiso `ver_todos_los_experimentos`), RF-HIS-01 (historial propio, sin
veredictos) y RF-TAB-01 (selector de experimento). Identificadores del capítulo 5 (sección 0):
el cupo (propuesto como RF-LAB-05) es parte de RF-LAB-02 y los resultados de referencia sin
artefactos (propuestos como RF-REF-01) son parte de RNF-05 (sección 1).

| Requisito | Pruebas |
|---|---|
| **RF-TAB-04** *(nuevo)* Elección de experimento: selector en el Panel, «Experimento de referencia (tesis)» por defecto y cada entrenamiento visible; para un entrenamiento, métricas de CV (media ± desvío), tiempos, hiperparámetros y, si se clasificó un conjunto etiquetado, métricas de prueba y matriz de confusión; el Investigador ve los suyos, Lector y Administrador todos con el dueño | `srv/test_lab_training.py::test_train_classify_compare_and_delete` (`/api/trainings/{id}/results` igual a los manifiestos y a la comparación; ajeno → 404; Lector → 200 con dueño); `srv/test_lab_api.py::test_analysts_see_only_their_own_datasets_trainings_and_classifications`; `srv/test_authorization.py::test_permission_routes_map_to_the_approved_codes`; `ui/screens.test.tsx` ("panel: selector de experimento", 2); `e2e/investigador.spec.ts` (paso 5) × 3 navegadores |
| **RF-LAB-02** · **RF-CFG-02** *(nuevo; propuesto como RF-LAB-05)* Cupo de entrenamientos en cola o en curso por usuario (2 por defecto, configurable de 1 a 20); rechazo con mensaje en castellano y auditado (`rechazo_entrenamiento`) | `srv/test_lab_api.py::test_training_quota_per_user_is_enforced_audited_and_configurable`; `srv/test_authorization.py::test_every_setting_has_bounds`; `e2e/must.spec.ts` (el parámetro aparece en Configuración) |
| **RF-AUT-02** · **RF-TAB-04** · Lector: resultados de todos los experimentos, nunca los conjuntos ni los resultados fila por fila; sin auditoría, historial, clasificación ni entrenamiento | `srv/test_lab_api.py::test_listing_detail_and_permissions`, `::test_analysts_see_only_their_own_datasets_trainings_and_classifications`; `srv/test_authorization.py::test_reader_is_read_only`; `ui/screens.test.tsx` ("entrenamiento ajeno: el Lector no tiene enlace al conjunto…"); `e2e/must.spec.ts` ("lector: …"); `e2e/extended.spec.ts` ("lector: …") |
| **Soporte** · Migración `0008`: elimina las 3 tablas y los 2 enums, renombra los perfiles, fija sus permisos, audita en una base con usuarios y vuelve atrás | `srv/test_migration.py::test_0008_renames_profiles_drops_alerts_and_audits_an_existing_deployment`, `::test_upgrade_downgrade_round_trip`, `::test_seeds_match_p29`, `::test_tables_and_naming_convention`, `::test_enum_types_match_python` |
| **Interfaz** · Barra lateral: Experimentos (Panel, Conjuntos de datos, Entrenamientos, Comparación), Análisis, Administración | `ui/nav.test.tsx` (3 perfiles × 2 + grupos); `e2e/must.spec.ts`; `e2e/round.spec.ts` ("recorrido: …" × 3 perfiles) |

## 3g. Autorregistro y nombre de los entrenamientos (02/12, contrato 3.1.0)

Decisiones en `docs/decisiones-replanteo.md` (sección «Autorregistro con aprobación», D11 a D20);
esquema en `docs/db-schema.md`, sección 23 (migración `0009`). El nombre y los filtros de los
entrenamientos, propuestos como RF-LAB-06, son **RF-LAB-04** en el capítulo 5 (sección 0).

| Requisito | Pruebas |
|---|---|
| **RF-AUT-04** *(nuevo)* Registro con aprobación (autorregistro): «Crear cuenta» con usuario, correo, contraseña (misma política y lista de requisitos en vivo), nombre opcional y «¿Para qué vas a usar la plataforma?»; modo por instalación (`registro_usuarios`: con aprobación, abierto o cerrado); cuenta pendiente que no inicia sesión («Tu cuenta está pendiente de aprobación.» solo con la contraseña correcta; con una incorrecta, el mensaje genérico); aprobación (perfil a elegir, Investigador por defecto, sin escalada) o rechazo (motivo opcional) en Usuarios › Solicitudes con `gestionar_usuarios`; correo a quienes aprueban y al solicitante; límite por IP; sin cambio obligatorio de contraseña; todo auditado | `srv/test_registration.py` (20 casos: los tres modos y el modo abierto sin Investigador, inicio de sesión pendiente y rechazado, aprobar con el perfil por defecto o elegido, rechazar con y sin motivo, permisos con Investigador y Lector, escalada, límite por IP, correos en Mailpit, auditoría, validaciones, usuarios creados por un administrador sin cambios); `srv/test_authorization.py::test_permission_routes_map_to_the_approved_codes`, `::test_every_setting_has_bounds`; `ui/registration.test.tsx` (formulario, motivo obligatorio y máximo, error del servicio, modo cerrado, enlace «Crear cuenta», mensaje de cuenta pendiente, pestaña Solicitudes con conteo, aprobar y rechazar, modo en Configuración); `e2e/registration.spec.ts` (registro → pendiente → el administrador aprueba → inicia sesión; registro cerrado desde Configuración) × 3 navegadores |
| **RF-LAB-04** *(nuevo; propuesto como RF-LAB-06)* Organización de los entrenamientos: nombre editable de cada entrenamiento (por defecto, conjunto + fecha; solo el dueño lo cambia, auditado) y filtros: búsqueda por nombre en el selector del Panel y en Entrenamientos, filtro «Usuario» para quien ve todos los experimentos; el experimento de referencia siempre primero y nunca filtrado | `srv/test_training_names.py` (2: nombre por defecto, explícito y cambio por el dueño, 403 para el administrador, 404 para quien no lo ve, auditoría; filtros `q` y `user_id` que nunca amplían lo visible, `%` y `_` literales); `ui/screens.test.tsx` (selector del Panel con nombres, sin filtro «Usuario» para el Investigador); `ui/registration.test.tsx` (filtro por nombre y dueño); `e2e/investigador.spec.ts` (cambio de nombre y búsqueda en el Panel) y «administrador: busca entrenamientos…» × 3 navegadores |
| **Soporte** · Migración `0009`: cuentas existentes activas, nombres de los entrenamientos existentes, restricciones de estado y vuelta atrás | `srv/test_migration.py::test_0009_registration_state_and_training_names`, `::test_upgrade_downgrade_round_trip`, `::test_orm_models_match_migration`, `::test_enum_types_match_python`, `::test_seeds_match_p29` |
| **Soporte** · Contrato 3.1.0 (71 operaciones) | `srv/test_contract.py`; `npm run lint` (tipos generados desde `docs/openapi.json`) |

## 3h. «Continuar con Google» y recorrido guiado (02/12, contrato 3.2.0)

Decisiones en `docs/decisiones-replanteo.md` (sección «Google y recorrido», D21 a D32); esquema en
`docs/db-schema.md`, sección 24 (migración `0010`). RF-AUT-05 y RF-AYU-01 son los identificadores
del capítulo 5 (sección 0).

| Requisito | Pruebas |
|---|---|
| **RF-AUT-05** *(nuevo)* Inicio de sesión con Google: «Continuar con Google» (OpenID Connect, opcional): solo con `GOOGLE_CLIENT_ID` y `GOOGLE_CLIENT_SECRET`; flujo de código de autorización con PKCE (S256), `state` y `nonce`; validación del token de identidad (firma, emisor, audiencia, vencimiento, `email_verified`); la primera vez crea la cuenta según `registro_usuarios` pidiendo solo el motivo; una cuenta local con el mismo correo se vincula solo después de iniciar sesión una vez con su contraseña; sin contraseña local (no se cambia ni se recupera); misma sesión; auditado | `srv/test_google.py` (18 casos con un proveedor simulado que firma tokens reales: desactivado sin las dos variables, URL con PKCE/`state`/`nonce` y cookie firmada, audiencia/emisor/vencimiento/`nonce`/`email_verified` inválidos, firma ajena, `state` ajeno o sin cookie, cancelación, cuenta nueva pendiente → aprobada → entra, modo abierto con sesión, modo cerrado, vinculación solo con contraseña y solo con el mismo correo, cuenta ya vinculada a otro Google, cuenta desactivada, sin contraseña local, nombres de usuario); `srv/test_migration.py::test_0010_google_subject_optional_password_and_tour`; `ui/tour.test.tsx` (botón según la configuración, mensajes de la vuelta, «vincular», registro con Google); `e2e/tour.spec.ts` (botón oculto sin configuración y visible con ella) × 3 navegadores |
| **RF-AYU-01** *(nuevo)* Guía de uso: recorrido guiado: bienvenida en el primer ingreso (después del cambio obligatorio de contraseña) con «Hacer el recorrido» / «Más tarde»; resaltado de elementos reales con fondo atenuado, título, texto breve, Anterior / Siguiente / Saltar y contador; contenido según los permisos del perfil; botón «Ayuda» para repetirlo entero o por sección; página «Ayuda» con el mismo contenido como texto e ilustraciones animadas (respetan `prefers-reduced-motion`); marca por usuario (`fechaRecorridoUsuario`) y «Ver recorrido de nuevo» la borra | `srv/test_google.py::test_tour_is_offered_until_completed_and_can_be_reset`; `ui/tour.test.tsx` (pasos de Investigador, Lector y Administrador; bienvenida y «Más tarde»; recorrido completo con Anterior/Siguiente/Terminar; Saltar y Escape; no aparece si ya lo hizo ni durante el cambio obligatorio; página Ayuda y «Ver recorrido de nuevo»; una sección sola); `e2e/tour.spec.ts` (primer ingreso → cambio de contraseña → bienvenida → recorrido completo → no vuelve a aparecer → guía → «Ver recorrido de nuevo» → una sección desde el encabezado) × 3 navegadores |
| **Soporte** · Migración `0010` | `srv/test_migration.py::test_0010_…`, `::test_upgrade_downgrade_round_trip`, `::test_orm_models_match_migration`, `::test_enum_types_match_python` |
| **Soporte** · Contrato 3.2.0 (76 operaciones) | `srv/test_contract.py`; `srv/test_authorization.py` (rutas públicas y la regla del cambio obligatorio); `npm run lint` |

## 3i. Usuario asignado, nombre y apellido, inicio con el correo, fondo y guía (03/12, contrato 4.0.0)

Decisiones en `docs/decisiones-replanteo.md` («Correcciones del 03/12», D33 a D44); esquema en
`docs/db-schema.md`, sección 25 (migración `0011`).

| Requisito | Pruebas |
|---|---|
| **RF-AUT-01** · Inicio de sesión con nombre de usuario **o correo**; mismo mensaje genérico; los 5 intentos y los 15 minutos de bloqueo se cuentan por cuenta, se use uno u otro | `srv/test_usernames.py` (entra con el correo y con el usuario; mensaje genérico con un correo inexistente; bloqueo que suma intentos alternando usuario y correo; la cuenta solo de Google no entra con contraseña); `ui/identity.test.tsx` («Usuario o correo»); `e2e/registration.spec.ts` (la cuenta aprobada entra con su correo) × 3 navegadores |
| **RF-AUT-04** · Registro sin nombre de usuario: nombre(s) y apellido(s) obligatorios; RisQit asigna el usuario (apellido + inicial; + inicial del segundo nombre; + 2, 3, …); quien aprueba ve la propuesta, la puede editar con control en vivo de formato y unicidad, y aprueba; el correo de aprobación dice el usuario y que se puede entrar con él o con el correo; en «abierto», el usuario se muestra al terminar y en el correo de bienvenida. Formulario ancho en dos columnas, sin desplazamiento en 1920 × 1080 | `srv/test_usernames.py` (regla con nombres sintéticos: tildes, `ñ`, espacios, partículas, guion, apellido compuesto, segundo nombre, colisiones y sufijos, nombres cortos y largos, `check`); `srv/test_registration.py` (quien aprueba edita la propuesta: sugerencia, control, 422/409/200, contenido del correo; modo abierto con el usuario en la respuesta y en el correo; permisos de las dos rutas nuevas); `ui/registration.test.tsx` (sin campo de usuario, tarjeta ancha, éxito con el usuario en «abierto», propuesta editable con control en vivo); `e2e/registration.spec.ts` (registro → pendiente → aprobación con la propuesta editada y un nombre ocupado rechazado → entra; diseño sin desplazamiento en 1920 × 1080, columnas apiladas en el teléfono, orden de tabulación) × 3 navegadores |
| **RF-AUT-05** · Con Google: nombre y apellido tomados del perfil (`given_name`, `family_name`), editables en el formulario del motivo; misma regla de usuario | `srv/test_google.py` (nombres editados, nombres obligatorios); `ui/tour.test.tsx` (nombre precargado y corregido); `e2e/tour.spec.ts` (botón legible: texto oscuro sobre blanco) |
| **RF-USR-01** · Alta por un administrador con nombre(s) y apellido(s) obligatorios y el usuario propuesto por la regla (editable, con control en vivo); edición de nombres sin poder borrarlos | `srv/test_profiles.py::test_names_are_required_editable_and_audited`; `srv/test_registration.py` (alta sin nombres → 422); `ui/round.test.tsx`; `e2e/round.spec.ts` (propuesta «sinteticap…» reemplazada) y `e2e/forced.spec.ts` × 3 navegadores |
| **RF-USR-02** · «Mi cuenta» con nombre(s) y apellido(s); las cuentas migradas sin nombre lo completan al entrar (diálogo que no se cierra) | `srv/test_profiles.py::test_accounts_without_names_are_asked_for_them`; `srv/test_migration.py::test_0011_splits_full_names_into_given_names_and_surnames`; `ui/identity.test.tsx` (diálogo antes de la bienvenida, Escape no lo cierra); `ui/screens.test.tsx`, `ui/round2511.test.tsx` |
| **RF-AYU-01** · Identidad visual propia de la guía: borde con degradé violeta → cian animado, insignia «Guía», progreso en cian, ilustración por paso, tooltip más grande sobre un fondo más oscuro; igual en la bienvenida y la cabecera de Ayuda; quieto con `prefers-reduced-motion` | `ui/identity.test.tsx` (marco, insignia, ilustración `aria-hidden`, cabecera de Ayuda); `e2e/tour.spec.ts` (animación `guide-spin`, ancho ≥ 370 px, color del paso actual) × 3 navegadores |
| **Interfaz** · Pantallas públicas partidas: formulario y esfera de Bloch (canvas propio, ≤ 60 cuadros/s, en pausa con la pestaña oculta, quieta con `prefers-reduced-motion`, oculta en pantallas angostas) y lema sin «híbrida» | `ui/bloch.test.tsx` (cuadro quieto, pausa, decorativa); `ui/identity.test.tsx` (lema); `e2e/registration.spec.ts` (formulario completo sin desplazarse en 1920 × 1080 y 1366 × 768, teléfono, movimiento y cuadro idéntico con «reducir movimiento») × 3 navegadores; `e2e/round.spec.ts` (contraste AA con axe-core, en los dos temas) |
| **Soporte** · Migración `0011` y contrato 4.0.0 (78 operaciones) | `srv/test_migration.py::test_0011_…`, `::test_upgrade_downgrade_round_trip`, `::test_orm_models_match_migration`; `srv/test_contract.py`; `srv/test_authorization.py` (las 2 rutas nuevas con `gestionar_usuarios`); `npm run lint` |

## 3j. Sistema de detección de intrusiones (09/12, contrato 5.0.0), fase 1

Esquema en `docs/db-schema.md`, sección 26 (migración `0012`). Prioridad MoSCoW entre corchetes.
Los requisitos del laboratorio (RF-LAB-*), del autorregistro (RF-AUT-04) y de Google (RF-AUT-05)
quedan **retirados**.

| Requisito | Pruebas |
|---|---|
| **RF-PER-01** [Must; desde el 10/12 cubierto por RF-AUT-02 y RF-USR-01] · Perfiles Administrador / Analista / Auditor (renombrados desde Investigador / Lector) con 11 permisos; solo el administrador crea cuentas, con cambio obligatorio de contraseña; sin autorregistro, aprobación, modos de registro ni Google (rutas, interfaz, configuración y documentación) | `srv/test_migration.py::test_0012_…`; `srv/test_authorization.py` (mapa de rutas); `ui/nav.test.tsx`; `ui/ids.test.tsx` (inicio de sesión sin «Crear cuenta» ni Google); `e2e/extended.spec.ts` (rutas retiradas 404), `e2e/must.spec.ts` (Auditor de solo lectura), `e2e/forced.spec.ts` × 3 navegadores |
| **RF-LAB-00** [decisión de alcance, no RF desde el 10/12] · Se retiran la subida de conjuntos, los entrenamientos de usuario, el cupo, el selector de experimento y sus pantallas; el `trainer` se conserva; el experimento de referencia queda de solo lectura en «Evaluación de modelos» | `ui/nav.test.tsx`; `e2e/extended.spec.ts`; `e2e/must.spec.ts` (Evaluación de modelos) × 3 navegadores |
| **RF-SEN-01** [Must] · Sensor: el administrador lo inicia y detiene con una tasa (≤ `simulacion_tasa_maxima`); flujos del pool **sin** el conjunto de prueba común ni las submuestras de entrenamiento (verificado al armarlo y al cargarlo); IPs sintéticas deterministas de los rangos de documentación, rotuladas «simulada»; puerto y protocolo solo si la fuente los trae, nunca como atributos | `exp/test_stream.py` (exclusión por `flow_id`, por contenido float32 y por `splits/`); `srv/test_ids.py` (exclusión al cargar, IPs deterministas, 503 sin tráfico, tasa máxima, auditoría); `ui/ids.test.tsx`; `e2e/ids.spec.ts` × 3 navegadores |
| **RF-DET-01** [Must] · Detección con los 3 modelos multiclase activos; severidad 3/3 misma familia = Crítica, 3/3 familias distintas = Alta, 2/3 = Media, 1/3 = Baja; nace con RF + XGB (QSVC pendiente) y se recalcula con el QSVC; agrupación por origen + familia mayoritaria en una ventana (5 min) con ocurrencias | `srv/test_ids.py` (severidad, desempates, agrupación, recálculo con el QSVC); `ui/ids.test.tsx` (QSVC pendiente); `e2e/ids.spec.ts` × 3 navegadores |
| **RF-TRI-01** [Must] · Triaje Nueva → En revisión → Confirmada / Falso positivo → Cerrada, con asignación; veredicto (clase real + comentario) guardado como ejemplo etiquetado; todo auditado | `srv/test_ids.py` (transiciones válidas e inválidas, veredicto, auditoría, permisos); `ui/ids.test.tsx`; `e2e/ids.spec.ts` (tomar, veredicto, cerrar, historial; el Auditor sin controles) × 3 navegadores |
| **RF-NOT-01** [Must] · Resúmenes por correo (Mailpit en desarrollo) a quienes atienden alertas y los activaron; severidad mínima (Alta), ventana (5 min) y tope por hora; con severidad, familia, ocurrencias, hora y enlace, sin secretos ni datos de los flujos | `srv/test_ids.py` (destinatarios, ventana, tope, contenido sin IPs); `ui/ids.test.tsx` (Mi cuenta); `e2e/ids.spec.ts` (llega a Mailpit, sin IPs) × 3 navegadores |
| **RF-SOC-01** [Must] · Panel de operaciones como inicio: alertas abiertas por severidad, alertas en el tiempo, por familia y por estado, acuerdo entre modelos, orígenes principales y estado del sensor | `srv/test_ids.py` (resumen); `ui/ids.test.tsx`; `e2e/round.spec.ts` (contraste AA) y `e2e/ids.spec.ts` × 3 navegadores |
| **RF-AYU-01** [Should] · Ayuda y recorrido guiado reescritos por perfil | `ui/tour.test.tsx`; `e2e/tour.spec.ts` × 3 navegadores |
| **Soporte** · Migración `0012` y contrato 5.0.0 (61 operaciones) | `srv/test_migration.py`; `srv/test_contract.py`; `npm run lint` |

## 3k. Reentrenamiento con veredictos (09/12, contrato 5.0.0), fase 2

Esquema en `docs/db-schema.md`, sección 27 (migración `0013`).

| Requisito | Pruebas |
|---|---|
| **RF-REE-01** [Should] · El administrador reentrena con ≥ 20 veredictos: submuestra de entrenamiento de referencia (r = 0, `make retrain-base`) + flujos de las alertas con veredicto, **nunca** el conjunto de prueba (rechazado por `flow_id` y por contenido); opción «solo clásicos»; tiempo estimado desde los tiempos reales del experimento; evaluación en el conjunto de prueba común lado a lado con el activo; modelos registrados sin activar con manifiesto y SHA-256; los activa el administrador (auditado) | `exp/test_retrain_base.py`; `srv/test_retraining.py` (umbral, permisos, de punta a punta, rechazo de un flujo de prueba, activación y reversión auditadas); `ui/retraining.test.tsx`; `e2e/must.spec.ts` (sin base ni veredictos: no se puede lanzar y dice por qué) × 3 navegadores |
| **RF-EVO-01** [Should] · «Evaluación de modelos» → pestaña «Evolución y evaluación en vivo»: versiones de cada modelo multiclase activo (v1 = experimento de referencia; luego, sus reentrenamientos) con su F1 macro sobre el conjunto de prueba común, la fecha de la primera activación y «No activada» si nunca se activó; el administrador vuelve a una versión anterior (reversión) con la verificación SHA-256 y queda auditado (`cambio_modelo_activo` con `"reversion": true`) | `srv/test_retraining.py` (cadena de versiones, «no activada», 403 del Auditor, reversión auditada); `ui/retraining.test.tsx` (tabla, sin acciones para el Auditor, «Volver a esta versión»); `e2e/must.spec.ts`, `e2e/round.spec.ts` (contraste AA de la pestaña) × 3 navegadores |
| **RF-VIV-01** [Could] · «Evaluación en vivo (simulación)»: evaluación precuencial (Gama et al., 2014) de los tres modelos multiclase activos sobre el tráfico simulado, F1 macro y exactitud en una ventana deslizante (1.000 flujos por defecto; 500, 2.000 o 5.000), con marcas de cada activación o reversión; la etiqueta del conjunto de datos se usa **solo** para estas métricas | `srv/test_live_eval.py` (contra `f1_score` de scikit-learn, ventana que se desliza, marcas solo multiclase, 422 fuera de rango, permiso); `ui/live.test.tsx`; `e2e/must.spec.ts`, `e2e/round.spec.ts` (contraste AA) × 3 navegadores |
| **RF-RET-01** [Could] · Retención de alertas: una alerta **cerrada** hace más de `alerta_retencion_dias` días (365; 0 = sin límite) se **anonimiza** (IPs → 0.0.0.0, sin responsable ni comentario del veredicto; quedan la clase del veredicto y los atributos) o se **elimina** (la alerta, sus flujos y su veredicto), según `alerta_retencion_accion`; la corre el trabajador una vez por día y cada corrida queda auditada (`retencion_alertas`, solo conteos); las alertas abiertas nunca se tocan | `srv/test_retention.py` (anonimizar una sola vez, solo cerradas y vencidas, eliminar, 0 = sin límite, validación de los parámetros); `srv/test_migration.py` (parámetros sembrados); `ui/retention.test.tsx`; `e2e/must.spec.ts` × 3 navegadores |
| **Soporte** · Migraciones `0013` y `0014`, contrato 5.0.0 (65 operaciones) | `srv/test_migration.py`; `srv/test_contract.py`; `npm run lint` |
| **Soporte** · Migración `0015` (10/12): elimina las 5 tablas del laboratorio sin uso (`conjuntoDatos`, `claseConjunto`, `entrenamiento`, `modeloEntrenado`, `clasificacionConjunto`) y sus 2 tipos enumerados; la vuelta atrás las recrea vacías con el mismo esquema; el estado del sistema muestra la cola de reentrenamiento en lugar de las del laboratorio | `srv/test_migration.py::test_0015_…`; `srv/test_monitoring.py` |

## 4. Verificación de RNF-05 (clon limpio)

`scripts/clean_clone_check.sh`, corrido el 23/11/2026 con los puertos 80 y 443 liberados:

| Paso | Resultado |
|---|---|
| `git clone` del repositorio remoto (lo que está publicado) en un directorio temporal | ✓ |
| `.env` desde `.env.example` con secretos aleatorios; `make_certs.sh`; artefactos copiados (no se versionan) | ✓ |
| `docker compose up --build` (proyecto `risqit-rnf05`, volúmenes propios) | ✓ los 6 servicios: `db` y `api` *healthy*, `worker`, `trainer` y `web` corriendo; `migrate` terminó |
| `create-admin` + inicio de sesión por la API | ✓ 200 |
| `/api/health`, SPA en `/panel` | ✓ 200 / 200 |
| Modelos registrados / activos cargados | 112 / 6 |
| Encabezados de seguridad presentes | ✓ |
| Duración total | 27 s (con la caché de capas de Docker de esta PC; en una máquina sin caché se suma la descarga e instalación de dependencias) |
| **Repetición del 24/11** (`e95ac9e`, contrato 2.3.0, imagen del servicio construida una sola vez) | ✓ salud 200, inicio de sesión 200, 112 modelos registrados y 6 cargados, encabezados presentes, 24 s. Además, `make down && make up` en frío dos veces seguidas (la primera sin las imágenes): las dos a la primera, en 15 y 14 s |

## 5. Resumen final

Ver `docs/checkpoints/7-9-cierre.md` (cantidad de pruebas por suite, duraciones y limitaciones).

### Limitaciones conocidas

- **TLS autofirmado:** pensado para una instalación local; el navegador muestra una advertencia.
- **Lista local de contraseñas comunes:** no consulta servicios de filtraciones en línea.
- **Simulación cuántica sin ruido:** el QSVC usa el vector de estado exacto; no modela el ruido ni
  los límites de un procesador cuántico real. Sus tiempos son los de una simulación clásica.
- **Tráfico simulado** (desde el 09/12, contrato 5.0.0): RisQit es un IDS, pero su sensor
  transmite flujos de CIC-IDS2017 con IPs sintéticas; no captura tráfico de una red real.
- **Detección de datos personales por heurística** (nombres y patrones de valores): por eso el
  informe previo se revisa antes de confirmar.
