FROM python:3.13-slim

# Install system deps required by Playwright's Chromium
RUN apt-get update && apt-get install -y \
    libnss3 libatk1.0-0 libatk-bridge2.0-0 libcups2 libxkbcommon0 \
    libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libgbm1 libasound2 \
    fonts-liberation fonts-noto-color-emoji \
    && rm -rf /var/lib/apt/lists/*

# Install uv
COPY --from=ghcr.io/astral-sh/uv:0.6.6 /uv /usr/local/bin/uv

WORKDIR /app

# Install Python dependencies (cached layer)
COPY pyproject.toml uv.lock* ./
RUN uv sync --frozen

# Install Playwright Chromium browser
RUN uv run playwright install chromium

# Copy application code
COPY bot/ bot/
COPY games/ games/
COPY docs/effects.md docs/effects.md
COPY tests/ tests/
COPY migrations/ migrations/
COPY main.py config.yaml db_schema.md LICENSE ./

CMD ["uv", "run", "python", "main.py"]
