# RisQit — shortcuts. Run `make help` for the list.
SHELL := /bin/bash
EXP := uv run --project experiment python -m risqit_exp
COMPOSE := docker compose

.DEFAULT_GOAL := help
.PHONY: help up down logs certs test test-exp test-backend test-frontend prepare splits clipping pilot grid-smoke \
        grid stats report fmt lint lock env-check

help: ## Muestra esta ayuda
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS=":.*## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

env-check:
	@test -f .env || { echo "Falta .env: copiá .env.example a .env y completá los valores CHANGE_ME."; exit 1; }
	@! grep -q "=CHANGE_ME" .env || { echo "El .env todavía tiene valores CHANGE_ME."; exit 1; }
	@test -f infra/certs/server.crt || { echo "Falta el certificado: corré 'make certs'."; exit 1; }

up: env-check ## Construye y levanta la aplicación (https://localhost)
	$(COMPOSE) up -d --build

down: ## Detiene la aplicación (conserva la base de datos)
	$(COMPOSE) down

logs: ## Sigue los logs de todos los servicios
	$(COMPOSE) logs -f --tail=100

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
