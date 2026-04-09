# syntax=docker/dockerfile:1.7

ARG BASE_IMAGE=ghcr.io/magnus5405/rust-verification-container-base:v1
FROM ${BASE_IMAGE}

ENV VIRTUAL_ENV="/opt/venv"
ENV PATH="/home/vscode/.cargo/bin:/home/vscode/.elan/bin:/home/vscode/.opam/default/bin:${VIRTUAL_ENV}/bin:${PATH}"

USER root

COPY requirements.txt /tmp/requirements.txt

RUN python3 -m venv ${VIRTUAL_ENV} \
    && --mount=type=cache,target=/root/.cache/pip ${VIRTUAL_ENV}/bin/pip install -r /tmp/requirements.txt
# If your Docker version complains about the inline mount syntax above, use:
# RUN --mount=type=cache,target=/root/.cache/pip \
#     python3 -m venv ${VIRTUAL_ENV} \
#     && ${VIRTUAL_ENV}/bin/pip install -r /tmp/requirements.txt

WORKDIR /workspaces/hax
COPY . .

COPY .devcontainer/scripts/lean-warmup.sh /usr/local/bin/lean-warmup.sh

LABEL org.opencontainers.image.source=https://github.com/magnus5405/rust-verification

CMD ["bash"]