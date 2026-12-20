# syntax=docker/dockerfile:1
FROM node:22-alpine AS ui
WORKDIR /ui
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim

WORKDIR /app
COPY requirements-linux.lock .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --timeout 60 --retries 10 -r requirements-linux.lock
COPY app/ app/
COPY alembic/ alembic/
COPY alembic.ini .
COPY --from=ui /ui/dist static/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001

EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.api:app --host 0.0.0.0 --port ${PORT:-8000} --no-access-log"]
