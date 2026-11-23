# RisQit backend image: used by api, worker and migrate (and by the test profile).
FROM ghcr.io/astral-sh/uv:0.13.8 AS uv

FROM python:3.12.16-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv PATH="/opt/venv/bin:$PATH" \
    OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /srv

FROM base AS deps
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

FROM deps AS runtime
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./
# The experiment's package (additional build context "experiment"): the trainer runs the exact
# same pipeline and hyperparameter search as the experiment (increment 6B). Same pinned versions.
COPY --from=experiment risqit_exp ./risqit_exp
ENV PYTHONPATH=/srv
# /lab: named volume of the lab (processed datasets, user models, results), writable only here.
RUN uv sync --frozen --no-dev \
 && useradd --system --uid 10001 --no-create-home risqit \
 && mkdir -p /lab && chown risqit /lab
USER risqit
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]

FROM runtime AS test
USER root
RUN uv sync --frozen
COPY tests ./tests
USER risqit
CMD ["pytest", "-q", "-p", "no:cacheprovider"]
