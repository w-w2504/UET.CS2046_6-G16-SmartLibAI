# ==============================================================================
# Dockerfile - Web Frontend Build Service (React + Vite)
# ==============================================================================

FROM node:22-alpine AS builder

WORKDIR /app/web

COPY web/package*.json ./
RUN npm ci

COPY web/ ./
COPY data/taxonomy.json /app/data/
COPY data/raw/sample_batch/catalog.jsonl /app/data/raw/sample_batch/
RUN npm run build

# Stage copy static files
FROM alpine:3.20

COPY --from=builder /app/web/dist/ /opt/web/

CMD ["sh", "-ec", "\
    mkdir -p /app/dist/assets; \
    cp -a /opt/web/assets/. /app/dist/assets/; \
    if [ -d /opt/web/covers ]; then \
      mkdir -p /app/dist/covers; \
      cp -a /opt/web/covers/. /app/dist/covers/; \
    fi; \
    cp /opt/web/index.html /app/dist/.index.html.new; \
    mv /app/dist/.index.html.new /app/dist/index.html"]

