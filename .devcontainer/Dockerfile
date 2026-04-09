FROM mcr.microsoft.com/devcontainers/rust:2-1-trixie

ENV DEBIAN_FRONTEND=noninteractive
ENV ELAN_HOME="/home/vscode/.elan"
ENV VIRTUAL_ENV="/opt/venv"
ENV PATH="/home/vscode/.cargo/bin:${ELAN_HOME}/bin:/home/vscode/.opam/default/bin:${VIRTUAL_ENV}/bin:${PATH}"
ENV ELAN_FILENAME="elan-x86_64-unknown-linux-gnu.tar.gz"

# Install dependencies
USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        jq=1.7.1-6+deb13u1 \
        yq=3.4.3-2 \
        nodejs=20.19.2+dfsg-1+deb13u2 \
        npm=9.2.0~ds1-3 \
        opam=2.3.0-1 \
        ocaml=5.3.0-3 \
        python3-pip=25.1.1+dfsg-1 \
        python3-venv=3.13.5-1 \
        z3=4.13.3-1 \
        just=1.40.0-1+b1 \
        ocaml-dune=3.17.2-1+b1 \
    && rm -rf /var/lib/apt/lists/*

# Set up OCaml environment and install dependencies
USER vscode
WORKDIR /home/vscode/
RUN opam init --disable-sandboxing --yes --no-setup
RUN opam install -y \
    base.v0.17.3 \
    core.v0.17.1 \
    batteries.3.10.0 \
    ocamlgraph.2.2.0 \
    angstrom.0.16.1 \
    ppx_yojson_conv.v0.17.1 \
    ppxlib.0.37.0 \
    ppx_deriving.6.1.1 \
    ppx_deriving_yojson.3.10.0 \
    ppx_inline_test.v0.17.1 \
    sedlex.3.7 \
    yojson.3.0.0 \
    fstar.2025.12.15 \
    visitors \
    easy_logging \
    zarith \
    core_unix \
    odoc \
    menhir \
    ocamlformat.0.27.0 \
    unionFind \
    progress \
    domainslib
RUN ln -sf /home/vscode/.opam/default/bin/fstar.exe /home/vscode/.opam/default/bin/fstar

# Clone Hax repository and set permissions
USER root
ARG HAX_REF=main
WORKDIR /mnt/
RUN git clone https://github.com/cryspen/hax.git \
    && cd hax \
    && git checkout "$HAX_REF" \
    && chown -R vscode:vscode /mnt/hax

# Set up Hax environment as vscode, not root
USER vscode
WORKDIR /mnt/hax/
RUN ./setup.sh

#set up the Aeneas Verification workspace
USER root
WORKDIR /aeneas_workspace/
RUN git clone https://github.com/AeneasVerif/aeneas.git \
    && chown -R vscode:vscode /aeneas_workspace/aeneas

USER vscode
WORKDIR /aeneas_workspace/aeneas
RUN eval "$(opam env)" && make setup-charon
RUN eval "$(opam env)" && make
RUN eval "$(opam env)" && make test
#RUN eval "$(opam env)" && make verify Uses Fsat, but we only care for the lean backend and benchmarks, so we skip this step. 


# Install Elan and set up Lean environment as vscode
WORKDIR /tmp/
RUN curl -OL https://github.com/leanprover/elan/releases/download/v4.2.0/$ELAN_FILENAME
RUN tar -xzf $ELAN_FILENAME
RUN /tmp/elan-init -y --no-modify-path

WORKDIR /home/vscode/
RUN elan --version
RUN lake --version

# Coverage reports for benchmark metrics
RUN cargo install cargo-llvm-cov --locked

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
