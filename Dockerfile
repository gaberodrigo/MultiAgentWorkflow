FROM python:3.13-slim

WORKDIR /app

# Install the package first (better layer caching), then copy the rest.
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .

COPY config ./config
COPY dashboard ./dashboard
COPY data ./data

ENV MAS_ROOT=/app \
    OLLAMA_HOST=http://ollama:11434 \
    MAS_DB=/app/data/mas.db

EXPOSE 8000

# Default: serve the dashboard. Run projects with:
#   docker compose exec app mas run "your request"
CMD ["mas", "serve", "--host", "0.0.0.0", "--port", "8000"]
