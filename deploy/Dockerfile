# 构建上下文 = 仓库根目录。docker compose 已配好；手工构建：
#   docker build -f deploy/Dockerfile -t online-reader .
FROM node:22-alpine AS web
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY reader/ ./reader/
COPY --from=web /build/frontend/dist ./frontend/dist
COPY deploy/online-reader-source.zip ./deploy/online-reader-source.zip
RUN groupadd -r reader && useradd -r -g reader reader \
    && mkdir -p /data && chown reader:reader /data
ENV READER_ENV=production \
    READER_BEHIND_PROXY=1 \
    READER_HOST=0.0.0.0 \
    READER_PORT=8765 \
    READER_DATA_DIR=/data
USER reader
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
    CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8765/api/v1/health',timeout=2)" || exit 1
CMD ["python", "-m", "reader.serve"]
