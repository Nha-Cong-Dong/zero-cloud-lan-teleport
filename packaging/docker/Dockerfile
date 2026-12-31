# Multi-stage headless image cho ZCL Teleport (không kéo PySide6/Qt).
# Giấy phép: GPL-3.0-or-later

FROM python:3.12-slim AS builder

WORKDIR /build
COPY pyproject.toml README.md LICENSE ./
COPY src ./src

RUN pip install --no-cache-dir --prefix=/install .

FROM python:3.12-slim AS runtime

LABEL org.opencontainers.image.title="ZCL Teleport Headless Daemon" \
      org.opencontainers.image.description="Truyền tệp và đồng bộ thư mục mạng nội bộ không đám mây (không giao diện)" \
      org.opencontainers.image.licenses="GPL-3.0-or-later" \
      org.opencontainers.image.url="https://tungkernel.github.io/#apps/teleport"

RUN groupadd --gid 1000 teleport \
    && useradd --uid 1000 --gid 1000 --create-home --shell /usr/sbin/nologin teleport \
    && mkdir -p /config /data \
    && chown -R teleport:teleport /config /data

COPY --from=builder /install /usr/local

ENV TELEPORT_HOME=/config \
    PYTHONUNBUFFERED=1

USER teleport
WORKDIR /data

VOLUME ["/config", "/data"]
EXPOSE 47474/tcp

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD teleport daemon status --json || exit 1

ENTRYPOINT ["teleport", "daemon", "run"]
CMD ["--auto-accept", "--dir", "/data", "--log-format", "json"]
