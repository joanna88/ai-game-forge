# The whole application in one image: the backend also serves the web page.

FROM node:24-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim AS backend
COPY --from=ghcr.io/astral-sh/uv:0.12.23 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY backend/src ./src
RUN uv sync --locked --no-dev

FROM python:3.13-slim
RUN useradd --uid 10001 --no-create-home aigameforge \
    && mkdir -p /app/data \
    && chown aigameforge /app/data
COPY --from=backend /app/backend /app/backend
COPY --from=frontend /build/dist /app/frontend/dist
ENV AIGAMEFORGE_IN_CONTAINER=true PATH=/app/backend/.venv/bin:$PATH
USER aigameforge
VOLUME /app/data
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --start-interval=1s CMD \
    ["python", "-c", "import os, urllib.request as r; r.urlopen('http://127.0.0.1:' + os.environ.get('AIGAMEFORGE_PORT', '8000') + '/api/health', timeout=3)"]
CMD ["aigameforge"]
