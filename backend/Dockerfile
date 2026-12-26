FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
WORKDIR /srv
COPY pyproject.toml requirements.lock ./
RUN pip install -r requirements.lock
COPY alembic.ini ./
COPY alembic alembic
COPY app app
RUN useradd --system --uid 10001 cpt
USER cpt
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"]
# Genau ein Prozess: Zeitplan, Brokerverbindung und Echtzeitkanal dürfen nicht doppelt laufen.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1"]
