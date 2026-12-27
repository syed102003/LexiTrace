FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    LEXITRACE_APPDATA_DIR=/tmp/lexitrace_appdata \
    LEXITRACE_HOST=0.0.0.0 \
    LEXITRACE_PORT=8080 \
    PORT=8080 \
    LEXITRACE_BACKEND_MODE=auto \
    LEXITRACE_DB_BACKEND=auto \
    LEXITRACE_PDF_BACKEND=auto \
    LEXITRACE_PDF_BROWSER=/usr/bin/chromium

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    chromium \
    libcairo2 \
    libpango-1.0-0 \
    libpangocairo-1.0-0 \
    libgdk-pixbuf-2.0-0 \
    shared-mime-info \
    fonts-noto-core \
    fonts-noto-ui-core \
    fonts-noto-unhinted \
    fonts-dejavu-core \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /workspace

COPY app/requirements.txt /workspace/app/requirements.txt
RUN pip install --upgrade pip && pip install -r /workspace/app/requirements.txt

COPY app /workspace/app

RUN mkdir -p /tmp/lexitrace_appdata && chmod -R 775 /tmp/lexitrace_appdata

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=8s --start-period=15s --retries=3 \
    CMD sh -c 'curl -fsS "http://127.0.0.1:${PORT:-8080}/healthz" || exit 1'

CMD ["sh", "-c", "gunicorn --bind 0.0.0.0:${PORT:-8080} --workers 1 --threads ${LEXITRACE_GUNICORN_THREADS:-4} --timeout 900 --graceful-timeout 30 app.wsgi:application"]
