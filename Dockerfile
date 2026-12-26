ARG WEB_PLATFORM=linux/amd64
FROM --platform=$WEB_PLATFORM node:22-bookworm-slim AS frontend
WORKDIR /build
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080 TINKILI_DB=/tmp/tinkili.sqlite3
WORKDIR /srv/tinkili
COPY requirements.txt .
RUN python -m pip install --disable-pip-version-check --no-cache-dir --only-binary=:all: -r requirements.txt && python -m pip check
COPY app/ app/
ENV TINKILI_MODEL_DIR=/opt/tinkili-model
RUN python app/assistant/encoder.py
COPY --from=frontend /build/dist/ web/dist/
USER 65532:65532
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=4s --start-period=10s CMD python -c "from urllib.request import urlopen; import os; urlopen('http://127.0.0.1:'+os.environ['PORT']+'/healthz',timeout=3)"
CMD ["sh","-c","exec python -m uvicorn app.main:app --no-proxy-headers --no-access-log --host 0.0.0.0 --port \"$PORT\""]
