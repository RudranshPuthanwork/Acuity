# Pinned Chromium + fonts so renders are byte-identical across machines.
FROM mcr.microsoft.com/playwright/python:v1.53.0-noble
RUN apt-get update && apt-get install -y --no-install-recommends make fonts-dejavu-core fonts-liberation \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md ./
COPY acuity ./acuity
RUN pip install --no-cache-dir "playwright==1.53.0" -e ".[dev]"
COPY . .
CMD ["make", "test", "demo", "mutate"]
