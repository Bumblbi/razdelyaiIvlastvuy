FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt \
    && python -c "from sqlcipher3 import dbapi2 as db; assert db.connect(':memory:').execute('PRAGMA cipher_version').fetchone()" \
    && useradd --uid 10001 --no-create-home lab \
    && install -d -m 700 -o lab -g lab /srv/data
COPY app ./app
COPY alembic.ini .
COPY migrations ./migrations
USER lab
EXPOSE 8000
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log"]
