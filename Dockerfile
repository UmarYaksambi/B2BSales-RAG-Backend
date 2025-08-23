# ---- Stage 1: Builder ----
# Use NVIDIA's CUDA 12.1 development image (includes build tools)
FROM nvidia/cuda:12.1.1-cudnn8-devel-ubuntu22.04 as builder

# Prevent interactive prompts during installation
ENV DEBIAN_FRONTEND=noninteractive

# Install Python 3.11 and system dependencies
RUN apt-get update && apt-get install -y \
    python3.11 \
    python3-pip \
    tesseract-ocr \
    poppler-utils \
    build-essential \
    libgl1-mesa-glx \
    && rm -rf /var/lib/apt/lists/* \
    && ln -s /usr/bin/python3.11 /usr/bin/python

WORKDIR /app

COPY requirements.txt .

# --- INSTALLATION ---
# 1. Install PyTorch with the correct index URL for CUDA 12.1
RUN pip install torch==2.2.2 torchvision==0.17.2 torchaudio==2.2.2 --extra-index-url https://download.pytorch.org/whl/cu121

# 2. Pre-compile the rest of the packages into wheels
RUN pip wheel --no-cache-dir --wheel-dir /app/wheels -r requirements.txt


# ---- Stage 2: Final Image ----
# Use the smaller NVIDIA CUDA runtime image
FROM nvidia/cuda:12.1.1-cudnn8-runtime-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive

# Install Python 3.11 and runtime system dependencies
RUN apt-get update && apt-get install -y \
    python3.11 \
    python3-pip \
    tesseract-ocr \
    poppler-utils \
    libgl1-mesa-glx \
    && rm -rf /var/lib/apt/lists/* \
    && ln -s /usr/bin/python3.11 /usr/bin/python

ENV PYTHONUNBUFFERED=1
ENV APP_ENV=development
ENV NVIDIA_VISIBLE_DEVICES=all
ENV NVIDIA_DRIVER_CAPABILITIES=compute,utility

WORKDIR /app

# --- CORRECTED INSTALLATION ---
# 1. Install PyTorch directly in the final image as well. This is more reliable than copying.
RUN pip install torch==2.2.2 torchvision==0.17.2 torchaudio==2.2.2 --extra-index-url https://download.pytorch.org/whl/cu121

# 2. Copy and install the pre-built wheels for the other packages
COPY --from=builder /app/wheels /wheels
RUN pip install --no-cache /wheels/*

# Copy the application source code
COPY ./main.py .
COPY ./core ./core
COPY ./models ./models
COPY ./services ./services
COPY ./routers ./routers

# Expose the port and update CMD for Cloud Run best practices
EXPOSE 8080
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "${PORT:-8080}"]