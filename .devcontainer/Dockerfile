FROM mcr.microsoft.com/devcontainers/rust:2-1-trixie

ENV DEBIAN_FRONTEND=noninteractive
ENV ELAN_HOME="/home/vscode/.elan"
ENV VIRTUAL_ENV="/opt/venv"
ENV PATH="${ELAN_HOME}/bin:/home/vscode/.opam/default/bin:${VIRTUAL_ENV}/bin:${PATH}"
ENV ELAN_FILENAME="elan-x86_64-unknown-linux-gnu.tar.gz"

# Install dependencies
USER root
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
        z3 \
        just \
        ocaml-dune \
    && rm -rf /var/lib/apt/lists/

# Clone Hax repository and set permissions
WORKDIR /mnt/
RUN git clone https://github.com/cryspen/hax.git
RUN chown -R vscode:vscode hax

# Set up OCaml environment and install dependencies
WORKDIR /home/vscode/
USER vscode
RUN opam init --disable-sandboxing --yes --no-setup
RUN eval $(opam env --switch=default)
RUN opam install -y \
    base core batteries ocamlgraph angstrom ppx_yojson_conv ppxlib \
    ppx_deriving ppx_deriving_yojson ppx_inline_test sedlex yojson fstar
RUN ln -sf /home/vscode/.opam/default/bin/fstar.exe /home/vscode/.opam/default/bin/fstar

# Set up Hax environment
WORKDIR /mnt/hax/
RUN ./setup.sh

# Install Elan (Lean version manager) and set up Lean environment
WORKDIR /tmp/
RUN curl -OL https://github.com/leanprover/elan/releases/download/v4.2.0/$ELAN_FILENAME
RUN tar -xzf $ELAN_FILENAME
WORKDIR /tmp/
RUN /tmp/elan-init -y --no-modify-path

# Install Lean 4.0.0 and set it as the default version
WORKDIR /home/vscode/
RUN elan --version
RUN lake --version

# Install Python dependencies in a virtual environment
USER root
COPY /requirements.txt /tmp/requirements.txt
RUN python3 -m venv ${VIRTUAL_ENV} \
    && ${VIRTUAL_ENV}/bin/pip install --no-cache-dir -r /tmp/requirements.txt

# Set up Hax workspace
WORKDIR /workspaces/hax
COPY . .

# Lean/Lake warmup script: pre-builds Hax and Qq packages so benchmarks don't
# fetch/compile them on first lake build (avoids 600s timeouts).
COPY .devcontainer/scripts/lean-warmup.sh /usr/local/bin/lean-warmup.sh

LABEL org.opencontainers.image.source=https://github.com/magnus5405/rust-verification

CMD ["bash"]
