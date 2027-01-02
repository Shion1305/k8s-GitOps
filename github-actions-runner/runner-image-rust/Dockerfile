# syntax=docker/dockerfile:1.26

# Keep both sources pinned to multi-platform OCI indexes. BuildKit selects the
# toolchain matching each output platform without running rustup under QEMU.
ARG RUST_IMAGE=rust:1.101.0-slim-bookworm@sha256:caa025454039d15b7ee1b7b546feda744fd691614fb9a9299c92b33459e0d7de
ARG GARM_IMAGE=harbor.shion1305.com/shion1305/garm-runner@sha256:c11081161c1084f2fabe78940cff9d5f608caf7e5a0e09474b5d5cfed41bd149

FROM ${RUST_IMAGE} AS rust-toolchain
# The official slim image has the minimal profile. ISUCON CI also runs fmt and
# clippy, so install these once in the image instead of on every ephemeral Pod.
RUN rustup component add rustfmt clippy \
    && rm -rf "$RUSTUP_HOME/downloads" "$RUSTUP_HOME/tmp"

FROM ${GARM_IMAGE}

# /home/runner is copied into the ephemeral /runner volume by entrypoint.sh.
# Keep Rust outside that tree so each new Pod shares the read-only image layer.
COPY --from=rust-toolchain --chown=runner:docker /usr/local/cargo /usr/local/cargo
COPY --from=rust-toolchain --chown=runner:docker /usr/local/rustup /usr/local/rustup

ENV CARGO_HOME=/usr/local/cargo \
    RUSTUP_HOME=/usr/local/rustup \
    PATH=/usr/local/cargo/bin:$PATH

# Check the copied toolchain in the final Ubuntu image without reinstalling it.
RUN rustup toolchain list \
    && rustc --version \
    && cargo --version \
    && cargo fmt --version \
    && cargo clippy --version
