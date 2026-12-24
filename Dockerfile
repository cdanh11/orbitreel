# Backend FastAPI + ffmpeg dùng cho Docker/Linux.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY backend /app/backend
RUN pip install /app/backend

RUN mkdir -p /app/data /app/cache/clips /app/out /app/assets/music
COPY assets/fonts /app/assets/fonts

WORKDIR /app/backend
EXPOSE 8000

CMD ["sh", "-c", "python -m app.bootstrap && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
