# Build context must contain only the two client archives.
FROM rust:1.91.1-slim-bookworm
RUN apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends pkg-config libssl-dev python3 python3-venv ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /build
COPY qmtl-sdk-*.crate ./
RUN --mount=type=cache,target=/usr/local/cargo/registry \
    tar -xzf qmtl-sdk-*.crate && cargo install --locked --debug --path /build/qmtl-sdk-0.1.0 && \
    rm -rf /build/qmtl-sdk-0.1.0
COPY qmtl_client-*.whl ./
RUN python3 -m venv /opt/qmtl && /opt/qmtl/bin/pip install --no-index --no-cache-dir qmtl_client-*.whl
ENV PATH="/opt/qmtl/bin:${PATH}" PYTHONDONTWRITEBYTECODE=1
WORKDIR /tmp
