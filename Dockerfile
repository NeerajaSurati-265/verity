# Verity playground image: FastAPI app + built web site + local speech models.
# Fictional businesses, fake data. Build: docker build -t verity .
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    HF_HOME=/app/models/hf DEMO_CALLERS_FILE=/app/state/demo_callers.json
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY pyproject.toml ./
COPY verity ./verity
RUN pip install -e .
# Local speech models, fetched at build time so the container needs no download at runtime.
RUN python -m piper.download_voices en_US-lessac-medium en_US-amy-medium en_GB-alan-medium \
        en_US-l2arctic-medium en_GB-vctk-medium hi_IN-priyamvada-medium \
        --data-dir models/piper \
 && python -c "from faster_whisper import WhisperModel; WhisperModel('small.en', device='cpu', compute_type='int8')"
COPY characters ./characters
COPY db ./db
COPY scripts ./scripts
COPY --from=web /web/dist ./web/dist
RUN mkdir -p /app/state /app/.cache && chown -R app:app /app/state /app/.cache /app/models
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).status == 200 else 1)"
CMD ["python", "-m", "scripts.container_start"]
