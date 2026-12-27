FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    LEXITRACE_APPDATA_DIR=/data/AppData \
    LEXITRACE_HOST=0.0.0.0 \
    LEXITRACE_PORT=5000 \
    LEXITRACE_BACKEND_MODE=auto \
    LEXITRACE_PDF_BROWSER=/usr/bin/chromium

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    chromium \
    fonts-noto-core \
    fonts-noto-ui-core \
    fonts-noto-unhinted \
    fonts-noto-cjk \
    fonts-dejavu-core \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /workspace

COPY app/requirements.txt /workspace/app/requirements.txt
RUN pip install --upgrade pip && pip install -r /workspace/app/requirements.txt

COPY app /workspace/app

RUN mkdir -p /data/AppData && chmod -R 775 /data/AppData

EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=8s --start-period=15s --retries=3 \
    CMD sh -c 'curl -fsS "http://127.0.0.1:${PORT:-5000}/api/system" || exit 1'

CMD ["sh", "-c", "gunicorn --bind 0.0.0.0:${PORT:-5000} --workers 1 --threads 8 --timeout 300 app.wsgi:application"]
