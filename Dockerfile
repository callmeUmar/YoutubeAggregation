FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/app/.cache/huggingface

WORKDIR /app

# CPU-only PyTorch first. From the default index, torch pulls CUDA wheels
# (several GB); requirements-analysis.txt then finds torch already installed.
RUN pip install --index-url https://download.pytorch.org/whl/cpu "torch>=2.1"

COPY requirements.txt requirements-analysis.txt ./
RUN pip install -r requirements.txt -r requirements-analysis.txt

COPY alembic.ini ./
COPY backend ./backend

# Non-root user. /app/data holds the SQLite file and /app/.cache/huggingface the
# sentiment model (downloaded on first use); both are volumes in docker-compose.yml.
RUN useradd --create-home --uid 1000 app \
    && mkdir -p /app/data /app/.cache/huggingface \
    && chown -R app:app /app/data /app/.cache
USER app

EXPOSE 8000
CMD ["uvicorn", "backend.api.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
