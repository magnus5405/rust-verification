FROM mcr.microsoft.com/devcontainers/rust:2-1-trixie

ENV DEBIAN_FRONTEND=noninteractive
ENV ELAN_HOME="/home/vscode/.elan"
ENV PATH="${ELAN_HOME}/bin:/opt/my-tools:${PATH}"

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        jq \
        yq \
        nodejs \
        npm \
        opam \
        ocaml \
    && rm -rf /var/lib/apt/lists/
