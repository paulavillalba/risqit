# Optional image for the `experiment` Compose profile: runs the grid inside Docker
# with the same locked environment used locally via uv.
FROM ghcr.io/astral-sh/uv:0.13.8 AS uv

FROM python:3.12.16-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv PATH="/opt/venv/bin:$PATH" \
    OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /work/experiment
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY risqit_exp ./risqit_exp
RUN uv sync --frozen --no-dev \
 && useradd --system --uid 10001 --no-create-home risqit
USER risqit
# Paths in config/experiment.yaml are relative to the repository root.
WORKDIR /work
ENTRYPOINT ["python", "-m", "risqit_exp"]
CMD ["grid"]
