# Pinned Chromium + fonts so renders are byte-identical across machines.
FROM mcr.microsoft.com/playwright/python:v1.53.0-noble
RUN apt-get update && apt-get install -y --no-install-recommends make tini fonts-dejavu-core fonts-liberation \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md ./
COPY acuity ./acuity
RUN pip install --no-cache-dir "playwright==1.53.0" -e ".[dev]"
COPY . .
# Default: the 1-minute offline demo, then re-check the committed real run from the cache (no key needed).
# Full check: docker run --rm acuity make test demo mutate reproduce
# To host the app publicly, start it with: acuity ui --public  (see README, "Put a live demo online")
EXPOSE 8765
# tini reaps the Chromium processes that finished renders leave behind.
ENTRYPOINT ["tini", "--"]
CMD ["make", "quick", "rescore"]
