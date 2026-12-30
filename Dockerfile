FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml README.md ./
COPY aiaudit ./aiaudit
COPY threats_library ./threats_library

RUN apt-get update && \
    apt-get install -y --no-install-recommends libatomic1 && \
    rm -rf /var/lib/apt/lists/* && \
    pip install --upgrade pip && \
    pip install ".[postgres]" && \
    playwright install chromium --with-deps

RUN mkdir -p /app/reports

EXPOSE 8000

CMD ["aiaudit", "server", "--host", "0.0.0.0", "--port", "8000"]
