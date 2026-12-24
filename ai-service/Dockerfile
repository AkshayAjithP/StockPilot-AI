# Stage 1: Release build (pure rustls — no OpenSSL dev dependency needed)
FROM rust:1-slim-bookworm AS builder

WORKDIR /app

# Copy manifests first to leverage Docker layer caching
COPY Cargo.toml Cargo.lock ./
RUN mkdir -p src/bin \
    && echo "pub fn _dummy() {}" > src/lib.rs \
    && echo "fn main() {}" > src/main.rs \
    && echo "fn main() {}" > src/bin/ingest.rs \
    && cargo build --release --locked --bin stockpilot-ai-service \
    && rm -rf src target/release/stockpilot-ai-service target/release/deps/stockpilot_ai_service*

# Copy real source and rebuild release binary (touch ensures Cargo invalidates dummy fingerprint)
COPY src ./src
RUN touch src/lib.rs src/main.rs && cargo build --release --locked --bin stockpilot-ai-service

# Stage 2: Minimal non-root runtime image
FROM debian:bookworm-slim AS runtime

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 appgroup \
    && useradd --system --uid 10001 --gid appgroup --no-create-home --shell /usr/sbin/nologin appuser

COPY --from=builder /app/target/release/stockpilot-ai-service /usr/local/bin/stockpilot-ai-service

ENV AI_SERVICE_HOST=0.0.0.0 \
    PORT=8080 \
    ENVIRONMENT=production

USER appuser

EXPOSE 8080

CMD ["/usr/local/bin/stockpilot-ai-service"]
