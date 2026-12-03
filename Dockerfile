# Stage 1: Build Flutter Web frontend
FROM ghcr.io/cirruslabs/flutter:stable AS flutter-builder

WORKDIR /frontend

# Copy dependency manifest first for layer caching
COPY eye_screening_app/pubspec.yaml ./
RUN flutter pub get

# Copy Flutter source and build release web bundle
COPY eye_screening_app/ ./
RUN flutter build web --release


# Stage 2: Python FastAPI + PyTorch ML backend serving Flutter Web static files
FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV MALLOC_ARENA_MAX=2
ENV OMP_NUM_THREADS=1
ENV MKL_NUM_THREADS=1
ENV OPENBLAS_NUM_THREADS=1

WORKDIR /app

# Install system dependencies required by psycopg2, Pillow, and OpenCV
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    libjpeg-dev \
    zlib1g-dev \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies (includes CPU PyTorch)
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend code and trained ML model weights
COPY backend/ ./

# Copy Flutter Web build output into backend static directory
COPY --from=flutter-builder /frontend/build/web /app/static

# Ensure storage directories exist
RUN mkdir -p /app/data/images /app/data/reports

ENV STATIC_DIR=/app/static
ENV UPLOAD_DIR=/app/data/images
ENV REPORT_DIR=/app/data/reports
ENV MODEL_PATH=/app/app/ml/best_glaucoma_model_refined.pth
ENV DR_MODEL_PATH=/app/app/ml/best_dr_model.pth

EXPOSE 8000

# Bind to Render's dynamic PORT (defaults to 8000 locally)
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
