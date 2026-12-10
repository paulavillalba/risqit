# RisQit — shortcuts. Run `make help` for the list.
SHELL := /bin/bash
EXP := uv run --project experiment python -m risqit_exp
COMPOSE := docker compose

.DEFAULT_GOAL := help
.PHONY: help up check down logs certs testset stream retrain-base test test-exp test-backend test-frontend e2e preview capturas prepare splits clipping pilot grid-smoke \
        create-admin reference-snapshot openapi smoke-real grid grid-detached grid-status grid-summary archive-original-kernel kernel-stages kernel-step \
        kernel-check imbalance-status reference stats report fmt lint lock env-check

help: ## Muestra esta ayuda
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS=":.*## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

env-check:
	@test -f .env || { echo "Falta .env: copiá .env.example a .env y completá los valores CHANGE_ME."; exit 1; }
	@! grep -q "=CHANGE_ME" .env || { echo "El .env todavía tiene valores CHANGE_ME."; exit 1; }
	@test -f infra/certs/server.crt || { echo "Falta el certificado: corré 'make certs'."; exit 1; }
	@grep -q "^MAILPIT_UI_AUTH=" .env || { echo "Falta MAILPIT_UI_AUTH en .env: copiá el bloque «Correo» de .env.example (README, sección «Correo»)."; exit 1; }
	@if grep -q "^MAIL_MODE=smtp" .env && ! grep -qE "^SMTP_PASSWORD=.+" .env; then \
		echo "Aviso: MAIL_MODE=smtp pero SMTP_PASSWORD está vacío; el correo no se va a poder enviar (README, sección «Correo»)."; fi

# Stages ONLY the common test set (test.parquet + schema.json) for the api's read-only mount
# (contract 2.4.0). The pool is never copied. Without data/processed the app still starts and
# the flow attributes show as unavailable.
testset:
	@mkdir -p data/testset data/retrain
	@if [ -f data/processed/test.parquet ] && [ -f data/processed/schema.json ]; then \
		cp -p data/processed/test.parquet data/processed/schema.json data/testset/; \
	else echo "Aviso: falta data/processed/test.parquet (make prepare); los atributos de los flujos de prueba no van a estar disponibles."; fi

stream: ## Arma el tráfico simulado del sensor en data/stream/ (pool sin el conjunto de prueba ni las submuestras de entrenamiento)
	cd experiment && uv run python -m risqit_exp stream --config ../config/experiment.yaml

retrain-base: ## Base del reentrenamiento en data/retrain/ (submuestras de entrenamiento multiclase de la r = 0, sin el conjunto de prueba)
	cd experiment && uv run python -m risqit_exp retrain-base --config ../config/experiment.yaml

up: env-check testset ## Construye y levanta la aplicación (https://localhost) y comprueba los modelos
	@$(COMPOSE) up -d --build --wait || { \
		echo "No se pudo levantar la aplicación. Estado de los servicios y últimos registros:"; \
		$(COMPOSE) ps -a; $(COMPOSE) logs --tail=40; exit 1; }
	@$(MAKE) -s check

check: ## Autocomprobación: servicios sanos y la API cargó los 6 modelos activos
	@$(COMPOSE) exec -T api python -m app.cli selfcheck || { \
		echo "Últimos registros de la API:"; $(COMPOSE) logs --tail=30 api; exit 1; }
	@./scripts/services_check.sh

down: ## Detiene la aplicación (conserva la base de datos)
	$(COMPOSE) down

logs: ## Sigue los logs de todos los servicios
	$(COMPOSE) logs -f --tail=100

create-admin: ## Crea el primer usuario con el perfil Administrador (pide la contraseña)
	$(COMPOSE) exec api python -m app.cli create-admin

reference-snapshot: ## Regenera results/referencia/manifiestos.json.gz desde ./artifacts (resultados del experimento de referencia)
	cd backend && uv run python -m app.registry.reference build ../artifacts ../results
	sha256sum results/referencia/manifiestos.json.gz

openapi: ## Exporta el contrato congelado a docs/openapi.json (solo con un cambio aprobado)
	cd backend && uv run python scripts/export_openapi.py

smoke-real: ## Prueba de punta a punta con los artefactos reales en una base descartable
	./scripts/smoke_real.sh

certs: ## Genera el certificado TLS autofirmado en infra/certs/
	./scripts/make_certs.sh

lock: ## Copia constraints.txt a ambos pyproject y regenera los uv.lock
	python3 scripts/sync_constraints.py
	cd experiment && uv lock
	cd backend && uv lock

test: test-exp test-backend test-frontend ## Corre la suite completa

test-exp: ## Pruebas del módulo experimental (incluye la igualdad de versiones)
	cd experiment && uv run pytest -q

# Separate Compose project (risqit-test): tearing it down never touches the running app.
TEST_COMPOSE := $(COMPOSE) -p risqit-test --profile test

test-backend: ## Pruebas del servicio contra un Postgres efímero (perfil test)
	$(TEST_COMPOSE) run --rm --build backend-test; \
	status=$$?; $(TEST_COMPOSE) down >/dev/null 2>&1; exit $$status

test-frontend: ## Pruebas unitarias del frontend (Vitest)
	cd frontend && npm test

e2e: ## Pruebas de punta a punta (Playwright: Chromium, Firefox y Edge) en un proyecto descartable
	./scripts/e2e.sh $(ARGS)

preview: capturas ## Alias de «capturas» (la vista previa del laboratorio se retiró con el contrato 5.0.0)

capturas: ## Capturas de las pantallas del IDS (ambos temas) en docs/capturas/ (pila desechable, tráfico sintético)
	mkdir -p docs/capturas
	CAPTURAS=1 ./scripts/e2e.sh --project=setup --project=chromium -g "capturas"

prepare: ## Prepara el dataset (incremento 1)
	$(EXP) prepare

splits: ## Genera submuestras y pliegues por condición (incremento 1)
	$(EXP) splits

clipping: ## Porcentaje de valores recortados a [0, π] por condición y partición
	$(EXP) clipping

pilot: ## Piloto de escala: tiempos de kernel y de ajuste, estimación de la grilla
	$(EXP) pilot

grid-smoke: ## Grilla mínima: 250 flujos al 50 %, ambas tareas (incremento 2)
	$(EXP) grid-smoke

grid: ## Grilla completa, reanudable (incremento 2)
	$(EXP) grid

grid-detached: ## Lanza la grilla separada de la sesión (sobrevive al cierre de la terminal)
	@mkdir -p logs
	@if [ -f logs/grid.pid ] && kill -0 $$(cat logs/grid.pid) 2>/dev/null; then \
		echo "La grilla ya está corriendo (pid $$(cat logs/grid.pid))."; exit 1; fi
	setsid nohup bash -c 'echo $$$$ > logs/grid.pid; exec $(EXP) grid' > logs/grid.log 2>&1 < /dev/null &
	@sleep 1; echo "Grilla lanzada (pid $$(cat logs/grid.pid)). Log: logs/grid.log · Estado: make grid-status"

grid-status: ## Unidades completas / con fallas / pendientes y ETA de la grilla
	@$(EXP) grid-status

archive-original-kernel: ## Archiva QSVC y SVM de la grilla original (P25)
	$(EXP) archive-original-kernel

kernel-stages: ## Grilla extendida: etapa A, regla, etapa B y desbalance (separado de la sesión)
	@mkdir -p logs
	@if [ -f logs/grid.pid ] && kill -0 $$(cat logs/grid.pid) 2>/dev/null; then \
		echo "Ya hay una corrida en curso (pid $$(cat logs/grid.pid))."; exit 1; fi
	setsid nohup scripts/kernel_stages.sh > logs/kernel_stages.log 2>&1 < /dev/null &
	@sleep 1; echo "Cadena lanzada (pid $$(cat logs/grid.pid)). Log: logs/kernel_stages.log"

kernel-step: ## Un paso suelto de la grilla extendida, separado de la sesión (STEP=B o imbalance)
	@mkdir -p logs
	@if [ -f logs/grid.pid ] && kill -0 $$(cat logs/grid.pid) 2>/dev/null; then \
		echo "Ya hay una corrida en curso (pid $$(cat logs/grid.pid))."; exit 1; fi
	setsid nohup scripts/kernel_step.sh $(STEP) > logs/kernel_step_$(STEP).log 2>&1 < /dev/null &
	@sleep 1; echo "Paso $(STEP) lanzado (pid $$(cat logs/grid.pid)). Log: logs/kernel_step_$(STEP).log"

kernel-check: ## Regla de frenado de la grilla extendida (STAGE=A o B)
	$(EXP) kernel-check --stage $(or $(STAGE),A)

imbalance-status: ## Avance del análisis complementario de desbalance
	@$(EXP) imbalance-status

grid-summary: ## Resumen descriptivo de la grilla (F1 de prueba y tiempos, media ± desvío entre repeticiones)
	$(EXP) grid-summary

reference: ## Referencia: RF y XGB con el pool completo y todos los atributos (fuera de la comparación)
	$(EXP) reference

stats: ## Pruebas estadísticas sobre los resultados guardados (incremento 3)
	$(EXP) stats

report: ## Exporta tablas y figuras a results/ (incremento 3)
	$(EXP) report

fmt: ## Formatea el código Python
	cd experiment && uv run ruff format . && uv run ruff check --fix .
	cd backend && uv run ruff format . && uv run ruff check --fix .

lint: ## Lint de Python y chequeo de tipos del frontend
	cd experiment && uv run ruff check . && uv run ruff format --check .
	cd backend && uv run ruff check . && uv run ruff format --check .
	cd frontend && npm run lint
