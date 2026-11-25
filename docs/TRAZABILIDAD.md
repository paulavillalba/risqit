# Trazabilidad de requisitos → pruebas

**Fecha:** 24/11/2026 · Cada requisito funcional (RF) y no funcional (RNF) de la especificación, y
cada requisito del alcance ampliado del 23/11 (incremento 6B y contrato 2.1.0), con la prueba que
lo verifica. Todos los datos de prueba son sintéticos salvo donde se indica "artefactos reales"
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

## 1. Requisitos de la especificación

### Módulo experimental

| Requisito | Qué se verifica | Pruebas |
|---|---|---|
| **RF-EXP-01** Base experimental: unión y depuración de los 8 CSV, prueba común, particiones reproducibles | Cada regla de depuración con conteos exactos por clase y en el orden aprobado (P14–P16); `flow_id` antes de depurar; prueba de 10.000 con piso de 100 por familia, disjunta del pool y sin gemelos float32; dos corridas → mismas huellas; submuestras con cuotas por mayor resto; pliegues estratificados; condiciones inviables | `exp/test_prepare.py` (23 pruebas, p. ej. `test_each_rule_removes_the_exact_rows_per_class`, `test_two_runs_produce_identical_fingerprints`, `test_no_test_vector_appears_in_the_pool`); `exp/test_splits.py` (18, p. ej. `test_generate_splits_twice_gives_identical_fingerprints`, `test_condition_with_too_few_per_class_is_inviable`); `exp/test_config.py` |
| **RF-EXP-02** RF, XGBoost, QSVC simulado y SVM clásico (control) bajo el mismo protocolo | Pipeline ajustado solo con el pliegue de entrenamiento, salida en [0, π] con 8 componentes y recorte registrado; QSVC mínimo de punta a punta (2 qubits, 20 muestras); profundidad leída del circuito; flags de kernel concentrado y de no convergencia; criterio de convergencia de RF; rondas de XGBoost; grilla del SVM de control; reutilización de puntajes del kernel | `exp/test_pipeline.py` (10); `exp/test_models.py` (14, p. ej. `test_minimal_qsvc_end_to_end_2_qubits_20_samples`, `test_kernel_concentration_flag_forced`); `exp/test_kernel_ext.py` (11); `exp/test_metrics.py` (6) |
| **RF-EXP-03** Arnés reanudable y artefactos con manifiesto | Reanudación por (condición, repetición); falla de un modelo registrada sin frenar el resto; solo la repetición 0 exporta artefactos; manifiesto completo y huella del joblib; joblib alterado → falla la verificación; predicciones sobre toda la prueba; líneas de base; versiones idénticas en `experiment/` y `backend/` | `exp/test_harness.py` (17, p. ej. `test_rerun_skips_completed_units`, `test_manifest_is_complete_and_hash_verifies`, `test_tampered_joblib_fails_verification`); `exp/test_shared_versions.py` (5); `exp/test_reference.py` (4); `exp/test_colab_notebook.py` (3) |
| Estadística y exportación (capítulo 7) | Pruebas exactas contra SciPy o fuerza bruta (Wilcoxon, Friedman/Iman-Davenport, McNemar, TOST, Spearman, bootstrap, Bayes); `stats` y `report` de punta a punta sobre una grilla sintética | `exp/test_stats.py` (11); `exp/test_harness.py::test_stats_and_report_run_end_to_end_on_the_synthetic_grid` |

### Servicio e interfaz

| Requisito | Qué se verifica | Pruebas |
|---|---|---|
| **RF-AUT-01** Inicio y cierre de sesión | Cookie `HttpOnly; Secure; SameSite=Strict` firmada y solo el hash del token en la base; cookie alterada rechazada; vencimiento a los 30 min de inactividad; cierre de sesión que revoca en la base; 5 fallos → bloqueo de 15 min con mensaje genérico; política de contraseñas (12+, lista local, sin composición, Argon2id) | `srv/test_auth.py` (13); `srv/test_passwords.py` (7); `e2e/must.spec.ts`: "inicio de sesión fallido…", "sin sesión, cualquier pantalla redirige…", "cerrar sesión revoca la sesión" |
| **RF-AUT-02** Autorización por perfiles, usuarios y auditoría | Toda ruta con una única guarda; cada ruta con los permisos aprobados; 403 auditado; Auditor de solo lectura; perfiles configurables con la salvaguarda del último gestor (también con concurrencia real y como red de seguridad en la base); usuarios sin escalada de privilegios; auditoría de solo agregado y filtrable; barra lateral exacta por perfil; el Auditor no ve controles de modificación | `srv/test_authorization.py` (10); `srv/test_profiles.py` (15); `srv/test_cli_audit.py` (3); `srv/test_migration.py::test_audit_log_is_append_only`; `ui/nav.test.tsx` (8); `ui/screens.test.tsx` ("el perfil Auditor no ve ningún control de modificación", 4); `e2e/must.spec.ts`: "administrador: barra completa…", "auditor: solo lectura…" |
| **RF-TAB-01** Tablero: filtros, tabla de modelos, matriz de confusión y métricas por clase | Resumen por condición (prueba, CV y 5 repeticiones), detalle por modelo con matriz, métricas por clase, recall por familia, curva PR y parámetros de entrenamiento del manifiesto | `srv/test_registry.py::test_metrics_summary`, `::test_metric_detail_and_importance`, `::test_models_list_and_detail`; `e2e/must.spec.ts`: "panel: tabla de modelos, matriz de confusión y métricas por clase" |
| **RF-TAB-02** Curvas de F1 macro vs. tamaño y vs. desbalance (Should) | Servicio `GET /api/metrics/curves`; dos gráficos en el Panel (media ± desvío de las 5 repeticiones, con vista de tabla), en las dos tareas | `srv/test_registry.py::test_metrics_grid_curves_conditions`; `e2e/must.spec.ts` ("panel: curvas de F1 macro, mapa de calor (binaria) e importancia…") |
| **RF-TAB-03** Importancia por permutación y mapa de calor (Could) | Barras horizontales del top 15 con desvío y la aclaración sobre atributos correlacionados, solo para RF y XGBoost (en QSVC y SVM se explica que no corresponde); mapa de calor tamaño × proporción por modelo, solo en la binaria, con una escala común | `exp/test_pilot_importance.py::test_permutation_importance_reports_every_raw_feature`; `srv/test_registry.py::test_metric_detail_and_importance`, `::test_metrics_grid_curves_conditions`; `e2e/must.spec.ts` (mismo test: 15 filas, sin importancia para el QSVC, sin mapa en la multiclase) |
| **RF-CFG-01** Modelo activo y configuración | Cambio atómico base + memoria; con un artefacto alterado no cambia nada; solo quien tiene "modificar configuración"; límites de cada parámetro | `srv/test_registry.py::test_switch_active_model_updates_db_and_memory`, `::test_switch_is_atomic_when_the_database_write_fails`, `::test_switch_to_a_tampered_artifact_changes_nothing`, `::test_only_configurers_can_switch_or_scan`, `::test_settings`; `srv/test_authorization.py::test_every_setting_has_bounds`; `e2e/must.spec.ts` ("administrador: … configuración, modelos …") |
| **RF-CLA-01** Clasificación de un flujo de prueba y de un registro manual | Flujo de prueba con las predicciones precalculadas y la etiqueta real; registro manual: RF y XGBoost al instante, QSVC `pendiente`; la validación nombra cada atributo con su problema; con o sin encabezado; polling del QSVC hasta que responde | `srv/test_classification.py` (`test_classify_test_flow_returns_stored_predictions_and_true_label`, `test_manual_row_classic_now_qsvc_pending`, `test_manual_row_validation_names_each_attribute`, `test_manual_row_with_header_in_any_order`); `ui/screens.test.tsx` ("clasificación manual: la validación indica qué atributo falla", "clasificar un flujo de prueba…", "el margen de decisión aclara…"); `e2e/must.spec.ts` ("clasificar un flujo de prueba: … QSVC del trabajador", "registro manual: la validación…"); `smoke` (QSVC del trabajador idéntico al experimento en 100 flujos reales) |
| **RF-CLA-02** Lote CSV (Should) | Tamaño máximo → 413; filas inválidas informadas; resumen por modelo y clase; tope configurable de filas para el QSVC; pestaña "Lote CSV" con los límites visibles | `srv/test_classification.py::test_batch_classification`, `::test_batch_limits_and_header`; `smoke` (lote de 100 flujos reales) |
| **RF-HIS-01** Historial filtrable y paginado | Filtros por período, modelo, origen y clase; paginación; desacuerdos marcados y resaltados; exportación CSV | `srv/test_classification.py::test_history_filters_pagination_and_disagreement`, `::test_history_requires_permission`; `ui/screens.test.tsx` (historial con desacuerdo); `e2e/must.spec.ts` ("historial: la clasificación aparece con su detalle y exportación") |
| **RNF-01** Seguridad | Argon2id, sesiones, bloqueo, `Origin` en métodos que modifican (ajeno o ausente → 403 auditado), mensajes genéricos, encabezados de seguridad de nginx (CSP, HSTS, nosniff, frame-ancestors) y redirección HTTP → HTTPS; la interfaz funciona sin violaciones de la CSP | `srv/test_auth.py`; `srv/test_passwords.py`; `srv/test_authorization.py::test_foreign_or_missing_origin_is_rejected_and_audited`; `e2e/headers.spec.ts` (7: encabezados en la SPA, la API y los errores, sin violaciones de CSP, HTTP → HTTPS) |
| **RNF-02** Integridad de los artefactos | SHA-256 verificado **antes** de `joblib.load` (registro, API y trabajador); artefacto alterado → rechazado y auditado; los archivos del laboratorio también se verifican antes de leerse | `srv/test_registry.py::test_tampered_or_invalid_artifacts_are_rejected_and_audited`, `::test_hash_is_checked_before_every_load_and_joblib_is_never_reached`; `srv/test_worker.py::test_worker_verifies_the_artifact_hash`; `srv/test_lab_training.py::test_jobs_verify_files_before_reading` |
| **RNF-03** Clasificación clásica en menos de 2 s | Tiempo de respuesta del registro manual con RF y XGBoost | `srv/test_classification.py::test_manual_row_classic_now_qsvc_pending` (`assert elapsed < 2.0`); `smoke` (artefactos reales) |
| **RNF-04** Una falla del trabajador nunca afecta los resultados clásicos | Falla inducida 3 veces → QSVC `fallido`, RF y XGBoost intactos; tiempo límite de 60 s mata el subproceso y reencola; recuperación al arrancar; dos trabajadores nunca toman la misma tarea | `srv/test_worker.py` (11, p. ej. `test_worker_failure_never_affects_classical_results`, `test_timeout_kills_the_child_and_requeues`, `test_two_workers_never_take_the_same_job`, `test_recovery_on_startup`) |
| **RNF-05** Un clon limpio se levanta con `docker compose up --build` | Clon del repositorio remoto, `.env` desde `.env.example`, certificado, artefactos copiados, pila completa, inicio de sesión, modelos registrados y cargados, encabezados | `rnf05` (sección 4) |
| **RNF-06** Interfaz en español con estados de carga y error visibles | Todas las pantallas en español; cada consulta muestra "Cargando…" o el error; las validaciones dicen qué falla | `ui/screens.test.tsx`; `e2e/*` (todas las aserciones de texto son en español) |
| **RNF-07** Funciones Must en Chromium, Firefox y Edge | La suite `e2e` completa corre en los tres navegadores (Edge para Linux instalado en la imagen de Playwright, P13) | `e2e/must.spec.ts`, `e2e/extended.spec.ts`, `e2e/headers.spec.ts` × 3 navegadores |

---

## 2. Alcance ampliado del 23/11 (incremento 6B)

| Requisito | Pruebas |
|---|---|
| Esquema ampliado (20 tablas, convención de nombres, enums, semillas, ida y vuelta de las migraciones 0001–0003) | `srv/test_migration.py` (12) |
| Límites visibles antes de subir un conjunto | `srv/test_lab_api.py::test_limits_are_published`; `ui/screens.test.tsx` ("confirmar un conjunto…": límites antes de elegir el archivo); `e2e/extended.spec.ts` ("laboratorio: límites…") |
| Análisis previo sin persistir nada: separador, codificación, CSV malformado, columnas usadas y excluidas con motivo, limpieza con conteos, tarea, qubits, submuestreo, estimación, checklist | `srv/test_lab_analysis.py` (19, p. ej. `test_cleaning_rules_with_exact_counts`, `test_unreadable_files_fail_with_a_reason`, `test_nothing_is_written`); `srv/test_lab_api.py::test_dry_run_persists_nothing` |
| Confirmación con la misma huella; el navegador reenvía el mismo archivo; confirmar solo si el checklist pasa entero | `srv/test_lab_api.py::test_confirm_requires_the_same_file`, `::test_confirm_with_failing_checklist_stores_nothing`; `ui/screens.test.tsx` ("checklist ok=false → botón deshabilitado", "confirmar reenvía el mismo archivo con la huella del análisis") |
| Seguridad de las subidas: tamaño (413), CSV malformado, inyección de fórmulas, path traversal | `srv/test_lab_api.py::test_upload_size_limits`, `::test_lab_paths_cannot_escape_the_volume`, `::test_names_from_users_never_build_paths`; `srv/test_lab_analysis.py::test_unreadable_files_fail_with_a_reason`; `srv/test_alerts_feedback.py::test_csv_cells_are_safe`, `::test_csv_writer_protects_headers_and_rows` |
| Entrenamiento idéntico al experimento (mismos pliegues, pipeline, grillas y regla de selección) en el servicio `trainer`; un trabajo a la vez; tiempo máximo; intentos; recuperación | `srv/test_lab_training.py` (8, p. ej. `test_training_equals_calling_the_experiment_directly`, `test_training_failure_retries_then_fails_without_side_effects`, `test_one_job_at_a_time_and_recovery`); `smoke` (entrenamiento de 300 filas sintéticas); `e2e/extended.spec.ts` ("laboratorio: … entrenamiento y comparación") |
| Clasificación de conjuntos y comparación en pantalla partida (métricas iguales a scikit-learn; atributos faltantes → rechazo) | `srv/test_lab_training.py::test_train_classify_compare_and_delete`, `::test_classification_needs_the_training_attributes`; `e2e/extended.spec.ts` |
| Alertas: creación, severidad calculada, QSVC tardío, una por solicitud, transiciones, asignación, comentarios, cierre con veredicto, exportación | `srv/test_alerts_feedback.py` (`test_severity_from_agreement`, `test_late_qsvc_updates_or_creates_the_alert`, `test_alerts_from_test_flows_and_one_per_request`, `test_alert_workflow_assignment_comments_and_verdict`, `test_alert_export`); `ui/screens.test.tsx` (Auditor sin gestión); `e2e/extended.spec.ts` ("alertas: …", "auditor: ve las alertas pero no puede gestionarlas") |
| Retroalimentación desde el historial y al cerrar una alerta; exportación que se puede volver a subir | `srv/test_alerts_feedback.py::test_history_verdict`, `::test_feedback_export_can_be_uploaded_again_for_retraining`; `ui/screens.test.tsx` (control positivo del analista) |
| Simulación en vivo: tasa respetada, una a la vez, detener en ≤ 1 s, feed | `srv/test_monitoring.py::test_simulation_rate_feed_and_single_instance`, `::test_simulation_needs_permission_and_models`; `e2e/extended.spec.ts` ("simulación en vivo: …") |
| Estado del sistema: colas, latidos, modelos, tiempos | `srv/test_monitoring.py::test_system_status`; `e2e/extended.spec.ts` ("estado del sistema: …") |
| Reportes CSV y vista imprimible | `srv/test_alerts_feedback.py::test_alert_export`; `e2e/must.spec.ts` (descarga del historial); `e2e/extended.spec.ts` ("vista imprimible: el CSS de impresión oculta la navegación") |
| Ley 25.326: detección de datos personales por nombre y por valores, exclusión por defecto, seudonimización HMAC-SHA256, el crudo nunca se guarda, retención y purga, eliminación con linaje | `srv/test_lab_analysis.py::test_personal_data_detection`, `::test_personal_columns_are_excluded_by_default_and_pseudonymized_on_request`, `::test_pseudonymization_rules`; `srv/test_lab_api.py::test_confirm_stores_only_the_processed_table`, `::test_retention_purge`, `::test_retention_days_are_fixed_at_upload`, `::test_delete_keeps_the_record_and_only_owner_or_admin` |

## 3. Cambios de los contratos 2.1.0 y 2.2.0 (23/11)

| Requisito | Pruebas |
|---|---|
| Columnas de puertos excluidas por defecto con el motivo "Atajo: identifica el servicio, no el comportamiento"; **inclusión a pedido por columna (2.2.0)** con advertencia visible, registrada en la ficha y auditada | `srv/test_lab_analysis.py::test_port_names_are_detected` (14 nombres), `::test_non_port_names_are_not_detected`, `::test_port_columns_are_excluded_with_the_shortcut_reason`, `::test_port_columns_are_flagged_and_excluded_by_default`, `::test_analyst_can_opt_back_in_per_port_column_with_a_warning`, `::test_only_detected_port_columns_can_be_kept`; `srv/test_lab_api.py::test_port_opt_in_is_recorded_in_the_dataset_record_and_audited`; `ui/screens.test.tsx` ("puertos: el analista puede volver a incluir…"); `e2e/extended.spec.ts` (excluida → incluida → advertencia en la ficha) |
| Cada usuario ve solo sus conjuntos, con sus entrenamientos y clasificaciones; `ver_todos_los_conjuntos` para Administrador y Auditor; eliminación solo del dueño o un administrador | `srv/test_lab_api.py::test_analysts_see_only_their_own_datasets_trainings_and_classifications`, `::test_view_all_datasets_is_seeded_for_admin_and_auditor_only`, `::test_delete_keeps_the_record_and_only_owner_or_admin`; `srv/test_migration.py::test_0003_round_trip_keeps_edited_grants`, `::test_seeds_match_p29` |
| El contrato del código coincide con `docs/openapi.json`, y los tipos de la interfaz con el contrato | `srv/test_contract.py::test_code_matches_the_frozen_contract`; `make lint` (`openapi-typescript --check`) |

## 3b. Cambios del contrato 2.3.0 (24/11) y del diseño

| Requisito | Pruebas |
|---|---|
| Historial: filtro «Solo desacuerdos» en el servidor y conteos exactos de las 4 tarjetas para los filtros vigentes (QSVC pendientes entre las solicitudes visibles) | `srv/test_classification.py::test_history_disagreement_filter_and_exact_summary`; `ui/screens.test.tsx` («historial: las tarjetas usan los conteos exactos…»); `e2e/must.spec.ts` («historial: el filtro «Solo desacuerdos» se aplica en el servidor») |
| Nombre completo opcional, editable en Usuarios y en Mi cuenta, auditado, con restricción en la base | `srv/test_profiles.py::test_full_name_is_optional_editable_and_audited`; `srv/test_migration.py` (ida y vuelta hasta `0004`, convención de nombres); `ui/screens.test.tsx` («mi cuenta: guardar el nombre completo…»); `ui/nav.test.tsx` («el menú de usuario muestra el nombre completo…») |
| La barra lateral se contrae y se expande con el logo (nombre accesible, tooltip, teclado) | `ui/nav.test.tsx` («el logo de la barra la contrae al riel…»); `e2e/must.spec.ts` («el logo de la barra lateral la contrae al riel y la vuelve a expandir») × 3 navegadores |
| Arranque en frío a la primera (`make up`) | Imagen del servicio construida una sola vez (`migrate`); verificado con `make down && make up` dos veces y `scripts/clean_clone_check.sh` (sección 4) |

## 3c. Cambios del contrato 2.4.0 (24/11)

| Requisito | Pruebas |
|---|---|
| Correo del usuario: opcional, único sin distinguir mayúsculas, validado, en Usuarios y Mi cuenta, auditado | `srv/test_recovery_mail.py::test_email_is_required_on_create_unique_case_insensitive_and_audited`, `::test_own_email_in_my_account`; `srv/test_migration.py` (ida y vuelta hasta `0005`, convención de nombres); `ui/screens.test.tsx` («mi cuenta: guardar el nombre y el correo…») |
| Recuperación: respuesta genérica, enlace + código de 6 dígitos, 30 min, un uso, 5 intentos, solo hashes, límites por cuenta e IP, sesiones revocadas, auditada | `srv/test_recovery_mail.py` (`test_recovery_answer_is_generic…`, `test_rate_limits_per_account_and_per_ip`, `test_reset_with_the_code_revokes_sessions_and_is_single_use`, `test_reset_with_the_link_clears_the_lockout`, `test_five_wrong_codes_invalidate_the_recovery`, `test_an_expired_recovery_is_rejected`); `ui/round.test.tsx`; `e2e/round.spec.ts` («recuperar la contraseña con el código del correo y después con el enlace», con Mailpit) × 3 navegadores |
| Envío fuera del pedido, con reintentos, errores SMTP en castellano, auditado; Mailpit en pruebas; «Probar envío de correo» | `srv/test_recovery_mail.py` (`test_test_email_button`, `test_a_failing_server_is_retried_and_explained_in_spanish`, `test_smtp_errors_are_explained_in_spanish`, `test_message_has_text_html_and_the_inline_logo`); `ui/round.test.tsx` («configuración: probar el envío…»); `e2e/round.spec.ts` («configuración: «Probar envío de correo»…») |
| Conjunto de prueba montado de solo lectura y verificado contra los manifiestos; atributos del flujo; exportación de la retroalimentación con atributos | `srv/test_exports_testset.py` (`test_fingerprint_is_the_experiments`, `test_flow_detail_shows_the_verified_attributes`, `test_a_test_set_that_does_not_match_the_manifests_is_not_shown` × 3); `srv/test_alerts_feedback.py::test_feedback_export_can_be_uploaded_again_for_retraining` |
| Clasificar: el clic abre el panel con los 3 modelos y la etiqueta real; «Modificar y reclasificar»; formulario por atributo | `ui/screens.test.tsx` (3 pruebas de clasificación); `e2e/must.spec.ts` («clasificar un flujo de prueba: panel…»); `e2e/round.spec.ts` («modificar y reclasificar…») |
| Exportaciones CSV (Excel en castellano) y PDF, auditadas | `srv/test_exports_testset.py` (`test_every_export_in_both_formats_is_audited`, `test_pdf_has_the_header_on_every_page_and_page_x_of_y`, `test_dashboard_summary_csv_is_readable`); `srv/test_alerts_feedback.py::test_csv_cells_are_safe`; `e2e/round.spec.ts` («exportar el historial en PDF») |
| Contraste WCAG AA en los dos temas (avisos, errores, matriz, mapa de calor) | `e2e/round.spec.ts` (axe-core, 4 pruebas); `ui/contrast.test.ts` |
| Usuarios, Perfiles, Configuración y Modelos sin edición en la tabla (menú ⋯, panel lateral, confirmación) | `ui/round.test.tsx` (2 de usuarios); `e2e/round.spec.ts` («usuarios: panel de alta…») |
| Título de la pestaña «RisQit · <pantalla>»; recorrido de cada pantalla por perfil sin errores de consola, CSP ni pedidos | `e2e/round.spec.ts` («título de la pestaña…», «recorrido: …» × 3 perfiles) |

## 3d. Cambios del contrato 2.5.0 (24/11)

| Requisito | Pruebas |
|---|---|
| Cambio obligatorio de contraseña: lo activa el alta o el restablecimiento por un administrador; no el restablecimiento por correo ni Mi cuenta; `create-admin` lo deja apagado | `srv/test_forced_password.py` (`test_created_user_must_change_and_the_change_clears_the_flag`, `test_admin_reset_sets_the_flag_again_and_my_account_change_does_not`, `test_email_recovery_never_sets_the_flag_and_clears_a_pending_one`, `test_cli_first_admin_chooses_their_own_password`); `srv/test_migration.py` (ida y vuelta hasta `0006`) |
| Mientras está pendiente, toda ruta salvo `me`, `password` y `logout` responde 403 `cambio_contrasena_requerido`, auditado | `srv/test_authorization.py::test_pending_password_change_blocks_every_route_but_three` (recorre todas las rutas); `srv/test_forced_password.py::test_logout_is_allowed_while_the_change_is_pending` |
| Pantalla «Elegí tu contraseña» sin navegación; cualquier pantalla lleva ahí; distinta de la actual; demás sesiones revocadas; `cambio_contrasena_obligatorio` | `ui/password.test.tsx` («con el cambio pendiente…»); `e2e/forced.spec.ts` («cambio obligatorio…», con axe-core) × 3 navegadores |
| Correo obligatorio al crear; «Sin correo» para los existentes; «Debe elegir contraseña» en Usuarios | `srv/test_profiles.py::test_create_user_validates_and_audits`; `srv/test_forced_password.py::test_users_list_shows_the_pending_change`; `ui/round.test.tsx` (usuarios); `e2e/forced.spec.ts` |
| Lista de requisitos en vivo (ícono + texto, `aria-live`), lista de contraseñas comunes igual a la del servidor, medidor de seguridad, «Mostrar contraseña», botón deshabilitado hasta cumplir, en los 5 lugares | `ui/password.test.tsx` (4 pruebas, incluida la comparación de las dos listas); `ui/round.test.tsx` («restablecer con el enlace…»); `e2e/forced.spec.ts` («Mostrar contraseña…»); `e2e/round.spec.ts` (alta, recuperación, Mi cuenta) |
| 2.5.1: el administrador cambia el correo pero no lo borra (422); quien no tiene sigue editable con «Sin correo» | `srv/test_recovery_mail.py::test_administrator_changes_the_email_but_cannot_clear_it`; `ui/round.test.tsx` («el correo se puede cambiar pero no borrar…») |
| Matriz de confusión: un decimal y cada fila suma 100,0 % (mayor resto); colores visibles en los dos temas | `ui/round.test.tsx` («porcentajes por fila…», «matriz de confusión binaria…»); `ui/contrast.test.ts` (4 pruebas); `e2e/round.spec.ts` (axe-core en el Panel) |

## 3e. Ronda de pruebas del 25/11 (contrato 2.6.0)

| Requisito | Pruebas |
|---|---|
| Los modelos activos siempre cargan al iniciar; si no, el motivo en Modelos, Estado del sistema y los registros; un montaje vacío no se audita como manipulación; autocomprobación | `srv/test_startup_selfcheck.py` (7 pruebas); `srv/test_worker.py::test_active_qsvc_models_are_warmed`; `ui/startup.test.tsx` (3 pruebas); `make check` en `make up`, `make e2e` y `make smoke-real` |
| Usuarios creados antes de `0006` que nunca ingresaron: cambio obligatorio | `srv/test_migration.py::test_0007_flags_admin_created_users_that_never_logged_in`; verificación con un inicio de sesión real (checkpoint `ronda-25-11.md`) |
| Aviso de bloqueo tras un intento fallido; editar oculta el error | `ui/round2511.test.tsx` («inicio de sesión: el aviso de bloqueo…») |
| «Desbloquear» en Usuarios, auditado | `srv/test_round_25_11.py` (3 pruebas); `ui/round2511.test.tsx` («usuarios: Desbloquear…»); `srv/test_authorization.py` (mapa de permisos) |
| Menús ⋯ y Exportar como popover en un portal, hacia arriba si no hay lugar, teclado | `ui/round2511.test.tsx` (2 pruebas) |
| Tasa de la simulación: rótulo, campo y API con el máximo configurable (20 por defecto) | `srv/test_round_25_11.py::test_simulation_rate_follows_the_configured_maximum` |
| El Analista sembrado: clasifica (flujo, fila y lote), simula, sube conjuntos, entrena y compara | `e2e/analista.spec.ts` × 3 navegadores |
| 2.6.1: el usuario cambia su correo en Mi cuenta pero no lo borra (422) | `srv/test_recovery_mail.py::test_own_email_can_be_changed_but_not_cleared_in_my_account`; `ui/round2511.test.tsx` («mi cuenta: el correo propio…») |
| Archivos de ejemplo y plantilla del lote | `ui/round2511.test.tsx` (2 pruebas: plantilla, ejemplo, copias idénticas); `e2e/analista.spec.ts` (lote y fila manual) |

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
- **Simulación en vivo dentro de la API:** si la API se reinicia, se detiene (queda auditado).
- **Detección de datos personales por heurística** (nombres y patrones de valores): por eso el
  informe previo se revisa antes de confirmar.
