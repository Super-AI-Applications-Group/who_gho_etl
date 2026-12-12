# syntax=docker/dockerfile:1

# Stage 1: build the virtualenv with the official uv image (Python 3.13 on Alpine)
FROM ghcr.io/astral-sh/uv:0.11.8-python3.13-alpine AS builder

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Install dependencies first (cached unless lock/pyproject change)
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-dev

# Copy the project and install it
COPY . /app
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev

# Stage 2: slim Alpine runtime with only the virtualenv and app code
FROM python:3.13-alpine AS runtime

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    ETL_DB_PATH=/app/data/gho.sqlite3

WORKDIR /app

COPY --from=builder /app /app

ENTRYPOINT ["python", "-m", "src.etl"]
CMD []
