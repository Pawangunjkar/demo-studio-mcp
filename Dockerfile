FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PORT=8080 \
    MCP_TRANSPORT=streamable-http \
    HOME=/tmp \
    DEMO_STUDIO_HOME=/tmp/demo-studio

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    ffmpeg \
    fonts-inter \
    fonts-noto-color-emoji \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md LICENSE* ./
COPY *.py ./
COPY templates ./templates

RUN pip install --no-cache-dir . \
    && python -m playwright install --with-deps chromium \
    && groupadd -r appuser \
    && useradd -r -g appuser -d /tmp -s /sbin/nologin appuser \
    && mkdir -p /tmp/demo-studio \
    && chown -R appuser:appuser /app /tmp/demo-studio

USER appuser

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
    CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8080')+'/health')" || exit 1

CMD ["python", "-m", "server"]
