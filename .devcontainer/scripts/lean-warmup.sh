#!/usr/bin/env bash
# Warmup Lean/Lake Hax and Qq packages during devcontainer creation.
# This pre-downloads and pre-builds the Hax Lean proof dependencies so that
# individual benchmarks do not need to fetch and build them (which causes
# 600s timeouts when done per-benchmark).
set -euo pipefail

WARMUP_DIR="${LEAN_HAX_WARMUP_DIR:-/opt/lean-hax-warmup}"
LAKE_PACKAGES_DIR="$WARMUP_DIR/.lake/packages"

# If warm cache already exists (e.g. from persisted volume), skip.
if [[ -d "$LAKE_PACKAGES_DIR/Hax" && -d "$LAKE_PACKAGES_DIR/Qq" ]]; then
    echo "[lean-warmup] Hax and Qq packages already present in cache, skipping."
    exit 0
fi

echo "[lean-warmup] Pre-building Hax Lean packages (this may take several minutes on first run)..."

mkdir -p "$WARMUP_DIR"
# Volume may be root-owned on first create; ensure current user can write
sudo chown -R "$(id -u):$(id -g)" "$WARMUP_DIR"
cd "$WARMUP_DIR"

# Create minimal lakefile.toml matching the structure used by benchmark Hax extraction.
# Same [[require]] as in tools.py _ensure_hax_lakefile.
cat > lakefile.toml << 'LAKEFILE'
name = "warmup"
version = "0.1.0"
defaultTargets = ["warmup"]

[[lean_lib]]
name = "warmup"
roots = ["extraction"]

[[require]]
name = "Hax"
git.url = "https://github.com/cryspen/hax"
git.subDir = "hax-lib/proof-libs/lean"
rev = "main"
LAKEFILE

# Minimal extraction module so lake build has a target.
mkdir -p extraction
echo 'import Hax' > extraction/warmup.lean

# Download dependencies (Hax + Qq) and build. Uses -j for parallelism.
lake update
lake build -j 0

echo "[lean-warmup] Done. Hax and Qq packages cached at $LAKE_PACKAGES_DIR"
