<<<<<<< dev/github-sdk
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
=======
FROM mcr.microsoft.com/devcontainers/rust:2-1-trixie

ENV DEBIAN_FRONTEND=noninteractive
ENV ELAN_HOME="/home/vscode/.elan"
ENV PATH="/home/vscode/.opam/default/bin:${ELAN_HOME}/bin:/opt/my-tools:${PATH}"

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        jq \
        yq \
        nodejs \
        npm \
        opam \
        ocaml \
        z3 \
    && rm -rf /var/lib/apt/lists/
RUN su - vscode -c "opam init --disable-sandboxing --yes --no-setup"
RUN su - vscode -c "eval \"$(opam env --switch=default)\" && opam install -y fstar"
RUN su - vscode -c "ln -sf /home/vscode/.opam/default/bin/fstar.exe /home/vscode/.opam/default/bin/fstar"
>>>>>>> main
