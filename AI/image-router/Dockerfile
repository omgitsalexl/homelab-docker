FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt .

RUN pip install -r requirements.txt

RUN groupadd --gid 10001 app \
    && useradd --uid 10001 \
        --gid 10001 \
        --no-create-home app

COPY --chown=app:app main.py .

USER app

EXPOSE 8080

CMD ["uvicorn", "main:app", \
     "--host", "0.0.0.0", \
     "--port", "8080"]
