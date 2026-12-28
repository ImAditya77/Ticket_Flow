FROM node:22-bookworm-slim AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/index.html frontend/vite.config.js ./
COPY frontend/src src
COPY frontend/tests tests
RUN npm test && npm run build

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && pip check
COPY backend/app app
COPY backend/migrations migrations
COPY backend/alembic.ini .
COPY --from=web /web/dist public
USER 10001:10001
EXPOSE 8080
CMD ["sh", "-ec", "python -m app.wait_db && python -m alembic upgrade head && python -m app.seed && exec python -m uvicorn app.portfolio:app --host 0.0.0.0 --port ${PORT:-8080}"]
