# 1) build the React frontend
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ .
RUN npm run build

# 2) Python API + OCR, serving the built frontend
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 1000 user
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/ backend/
COPY scripts/ scripts/
RUN python scripts/make_sample.py backend/app/sample_receipt.png \
    && python -c "from rapidocr_onnxruntime import RapidOCR; RapidOCR()"
COPY --from=web /web/dist frontend/dist
ENV SPLITSNAP_DB=/tmp/splitsnap.db
USER user
EXPOSE 7860
# Hugging Face uses 7860; Render and most hosts pass $PORT
CMD ["sh", "-c", "uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port ${PORT:-7860}"]
