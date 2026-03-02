FROM mcr.microsoft.com/devcontainers/rust:2-1-trixie

ENV DEBIAN_FRONTEND=noninteractive
ENV ELAN_HOME="/home/vscode/.elan"
ENV VIRTUAL_ENV="/opt/venv"
ENV PATH="${ELAN_HOME}/bin:/opt/my-tools:${VIRTUAL_ENV}/bin:${PATH}"

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        jq \
        yq \
        nodejs \
        npm \
        opam \
        ocaml \
        python3-pip \
        python3-venv \
    && rm -rf /var/lib/apt/lists/

COPY requirements.txt /tmp/requirements.txt
RUN python3 -m venv ${VIRTUAL_ENV} \
    && ${VIRTUAL_ENV}/bin/pip install --no-cache-dir -r /tmp/requirements.txt
