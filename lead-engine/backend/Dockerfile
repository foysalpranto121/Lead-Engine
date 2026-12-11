# LEAD ENGINE API (FastAPI). The database and uploads live in /data (a volume).
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    LE_DATA_DIR=/data LE_ENV=prod

WORKDIR /app
COPY requirements.txt .
COPY constraints.txt .
RUN pip install -r requirements.txt -c constraints.txt

COPY alembic.ini .
COPY alembic ./alembic
COPY app ./app

RUN useradd --create-home --uid 10001 le && mkdir -p /data && chown le /data
USER le
VOLUME ["/data"]
EXPOSE 8000

# The schema is brought up to date on every start, then the API runs behind the web proxy.
CMD ["sh", "-c", "python -m alembic upgrade head && exec python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips '*'"]
