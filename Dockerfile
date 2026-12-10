# One image, one port: Next builds static files into backend/cvdstudio/static, FastAPI serves them with the API.
FROM node:22-slim AS web
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN mkdir -p ../backend/cvdstudio && npm run build

FROM python:3.13-slim
# gmsh and cadquery-ocp wheels load these system libraries
RUN apt-get update && apt-get install -y --no-install-recommends \
      libgl1 libglu1-mesa libxrender1 libxcursor1 libxft2 libxinerama1 libgomp1 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
COPY --from=web /src/backend/cvdstudio/static ./cvdstudio/static
COPY examples/ ./examples/
ENV CVD_DATA_DIR=/data
VOLUME /data
EXPOSE 8000
CMD ["uvicorn", "cvdstudio.api:app", "--host", "0.0.0.0", "--port", "8000"]
