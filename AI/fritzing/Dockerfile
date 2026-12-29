FROM ghcr.io/kk4hfj/fritzing-mcp:latest

USER root

COPY parts/ /custom-parts/
COPY import.py /tmp/import.py

RUN /opt/venv/bin/python /tmp/import.py \
    && rm -rf /app/fritzing-mcp/cache \
    && rm -rf /custom-parts /tmp/import.py

USER fz