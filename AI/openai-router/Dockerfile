FROM ghcr.io/astral-sh/uv:python3.13-trixie-slim

WORKDIR /app

RUN groupadd --gid 10001 app \
    && useradd --uid 10001 \
        --gid 10001 \
        --no-create-home app

COPY pyproject.toml ./

RUN uv sync --no-dev --no-install-project

COPY main.py ./

ENV UV_CACHE_DIR=/tmp/uv-cache

USER app

EXPOSE 8000

CMD ["uv", "run", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
