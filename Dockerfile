FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.5 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1

COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --extra turso --no-install-project
COPY scamchecker ./scamchecker
RUN uv sync --frozen --no-dev --extra turso

ENV PORT=8000
ENV PATH="/app/.venv/bin:$PATH"
CMD ["sh", "-c", "uvicorn scamchecker.api:app --host 0.0.0.0 --port ${PORT}"]
