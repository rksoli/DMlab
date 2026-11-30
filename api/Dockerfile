FROM ghcr.io/astral-sh/uv:0.13.10 AS uv
FROM python:3.13-slim

COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    UV_PYTHON_DOWNLOADS=never

COPY pyproject.toml uv.lock ./
COPY ingestion/pyproject.toml ingestion/
COPY analytics/pyproject.toml analytics/
COPY api/pyproject.toml api/
RUN uv sync --locked --package api

COPY api/ api/
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
