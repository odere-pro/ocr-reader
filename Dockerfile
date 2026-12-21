FROM ghcr.io/astral-sh/uv:0.10.10@sha256:cbe0a44ba994e327b8fe7ed72beef1aaa7d2c4c795fd406d1dbf328bacb2f1c5 AS uv

FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS build
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /build
ENV UV_NO_CACHE=1 UV_PYTHON_INSTALL_DIR=/py
COPY docker/prune.py ./
RUN uv python install --quiet --no-bin 3.12.13 \
 && mv /py/cpython-3.12.13-linux-* /opt/python \
 && /opt/python/bin/python3.12 -I -B prune.py python /opt/python
COPY pyproject.toml uv.lock ./
RUN for group in worker server; do \
      uv export --quiet --frozen --no-emit-project --only-group "image-$group" --output-file "$group.txt" \
      && uv pip install --quiet --python /usr/local/bin/python3 --require-hashes --only-binary :all: \
           --target "/opt/$group" --requirement "$group.txt" || exit 1; \
    done \
 && mv /opt/server /opt/core \
 && cp -a /opt/core /opt/sidecar
COPY src /opt/worker
COPY src /opt/core
COPY src /opt/sidecar
RUN PY="/opt/python/bin/python3.12 -I -B prune.py site" \
 && $PY /opt/worker pyproject.toml adapters/api adapters/mcp adapters/dashboard adapters/cli adapters/models \
 && $PY /opt/core pyproject.toml adapters/cli adapters/models adapters/worker ops/gateway adapters/sidecar:wire.py \
 && $PY /opt/sidecar pyproject.toml adapters/api adapters/mcp adapters/dashboard adapters/container adapters/readers adapters/recipes adapters/no_model adapters/cli adapters/worker \
 && install -d -o 65532 -g 65532 -m 0700 /opt/data \
 && install -d -o 10002 -g 10001 -m 0700 /opt/sidecar-data

FROM node:24-slim@sha256:873f586f3794f52281bd039bf02c048a0be08fde619338f9941bad1eb6b34530 AS inspector-build
WORKDIR /build
COPY docker/inspector/package.json docker/inspector/package-lock.json ./
RUN npm ci --omit=dev --ignore-scripts --no-audit --no-fund \
 && install -d -o 65532 -g 65532 -m 0700 /opt/control

FROM gcr.io/distroless/nodejs24-debian13:nonroot@sha256:675c532423b908f9e56f9d60a4e62309b63cd2a3175acb90a46b96f7ee68e121 AS inspector
COPY --from=inspector-build /build/node_modules /app/node_modules
COPY docker/inspector/supervisor.mjs /app/
COPY --from=inspector-build --chown=65532:65532 /opt/control /control
USER 65532:65532
WORKDIR /tmp
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["/nodejs/bin/node", "/app/supervisor.mjs", "health"]
ENTRYPOINT ["/nodejs/bin/node", "/app/supervisor.mjs"]

FROM gcr.io/distroless/cc-debian13:nonroot@sha256:29ee70762214fe8190cea04ef1c0a84a8365879e047ce8f911ae5a5ab2355fa2 AS runtime
COPY --from=build /opt/python /opt/python
ENV PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONNOUSERSITE=1 OCR_READER_CONTAINER=1
USER 65532:65532
WORKDIR /tmp

FROM runtime AS worker
COPY --from=build /opt/worker /app
ENV OCR_READER_ALIVE_FILE=/tmp/alive
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["/opt/python/bin/python3.12", "-S", "-m", "adapters.container", "health", "worker"]
ENTRYPOINT ["/opt/python/bin/python3.12", "-m", "adapters.worker"]

FROM runtime AS core
COPY --from=build /opt/core /app
COPY --from=build --chown=65532:65532 /opt/data /data
COPY --from=build --chown=65532:65532 /opt/data /control
ENV OCR_READER_DATA_DIR=/data OCR_READER_WORK_DIR=/tmp
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["/opt/python/bin/python3.12", "-S", "-m", "adapters.container", "health"]
ENTRYPOINT ["/opt/python/bin/python3.12", "-m", "adapters.container"]
CMD ["api"]

FROM runtime AS sidecar
COPY --from=build /opt/sidecar /app
COPY docs/compliance/models.yaml /docs/compliance/models.yaml
COPY --from=build --chown=10002:10001 /opt/sidecar-data /data
ENV OCR_READER_DATA_DIR=/data OCR_SIDECAR_SOCKET=/run/ocr-sidecar/sidecar.sock
USER 10002:10001
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["/opt/python/bin/python3.12", "-m", "adapters.sidecar", "--ping"]
ENTRYPOINT ["/opt/python/bin/python3.12", "-m", "adapters.sidecar"]
