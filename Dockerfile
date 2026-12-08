FROM node:24-slim AS styles
WORKDIR /app
COPY package.json package-lock.json ./
COPY scripts/copy-jsoneditor.cjs ./scripts/
RUN npm ci --include=dev
COPY scss ./scss
RUN npm run css:build

FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.0 /uv /usr/local/bin/uv
ENV PATH="/app/.venv/bin:$PATH" PLAYWRIGHT_BROWSERS_PATH=/opt/playwright PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 xvfb xauth \
    && uv sync --locked --no-dev \
    && playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*
COPY . .
COPY --from=styles /app/apps/jobs/static/jobradar ./apps/jobs/static/jobradar
COPY --from=styles /app/apps/sources/static/vendor/jsoneditor ./apps/sources/static/vendor/jsoneditor
