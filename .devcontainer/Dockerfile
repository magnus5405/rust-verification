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
