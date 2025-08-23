# ---- Stage 1: Builder ----
FROM python:3.11-slim as builder

ENV DEBIAN_FRONTEND=noninteractive

# Install system packages needed to compile some Python deps
RUN apt-get update && apt-get install -y \
    build-essential \
    tesseract-ocr \
    poppler-utils \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .

# Pre-build Python wheels
RUN pip wheel --no-cache-dir --wheel-dir /app/wheels -r requirements.txt


# ---- Stage 2: Final Runtime Image ----
FROM python:3.11-slim

ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONUNBUFFERED=1
ENV APP_ENV=development

# Install only runtime libs (lighter than builder stage)
RUN apt-get update && apt-get install -y \
    tesseract-ocr \
    poppler-utils \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install prebuilt wheels (no compilers needed here)
COPY --from=builder /app/wheels /wheels
RUN pip install --no-cache /wheels/*

# Copy only app source (no build tools, no cache)
COPY ./main.py . 
COPY ./core ./core
COPY ./models ./models
COPY ./services ./services
COPY ./routers ./routers

# Expose port for Cloud Run
EXPOSE 8080
ENTRYPOINT ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port $PORT"]
