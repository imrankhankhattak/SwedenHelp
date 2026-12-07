# syntax=docker/dockerfile:1
# ---- build stage: install deps into a venv ----
FROM python:3.12-slim AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY requirements-app.txt .
RUN pip install -r requirements-app.txt

# ---- runtime stage: only the venv + source, run as non-root ----
FROM python:3.12-slim
ENV PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1 PORT=7860
RUN useradd --create-home --uid 1000 app
COPY --from=build /opt/venv /opt/venv
WORKDIR /app
COPY --chown=app:app app.py ./
COPY --chown=app:app rag/ rag/
COPY --chown=app:app ingest/__init__.py ingest/config.py ingest/db.py ingest/sources.yaml ingest/
USER app
EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://localhost:{os.environ[\"PORT\"]}/')" || exit 1
CMD ["python", "app.py"]
