FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml ./
COPY docs ./docs
RUN mkdir -p app && touch app/__init__.py && pip install --upgrade pip && pip install .

COPY app ./app
COPY alembic.ini ./
COPY alembic ./alembic
RUN pip install --no-deps --no-build-isolation .

EXPOSE 8000

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
