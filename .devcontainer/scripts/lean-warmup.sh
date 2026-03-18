#!/usr/bin/env bash
# Warmup Lean/Lake Hax and Qq packages during devcontainer creation.
# This pre-downloads and pre-builds the Hax Lean proof dependencies so that
# individual benchmarks do not need to fetch and build them (which causes
# 600s timeouts when done per-benchmark).
set -euo pipefail

# Use home dir so vscode can always write (no root-owned volume permissions).
WARMUP_DIR="${LEAN_HAX_WARMUP_DIR:-${HOME:-/home/vscode}/.cache/lean-hax-warmup}"
LAKE_PACKAGES_DIR="$WARMUP_DIR/.lake/packages"
LAKE_CACHE_DIR="${LEAN_LAKE_CACHE_DIR:-${HOME:-/home/vscode}/.cache/lean-lake-artifacts}"

# If warm cache already exists, skip.
if [[ -d "$LAKE_PACKAGES_DIR/Hax" && -d "$LAKE_PACKAGES_DIR/Qq" && -f "$WARMUP_DIR/lake-manifest.json" && -f "$WARMUP_DIR/lean-toolchain" ]]; then
    echo "[lean-warmup] Hax/Qq packages and manifest already present in cache, skipping."
    exit 0
fi

echo "[lean-warmup] Pre-building Hax Lean packages ..."

mkdir -p "$WARMUP_DIR"
mkdir -p "$LAKE_CACHE_DIR"
cd "$WARMUP_DIR"

# Create a benchmark-shaped lakefile.toml so warmup artifacts look like the
# per-benchmark Lean projects we generate later in tools.py.
cat > lakefile.toml << 'LAKEFILE'
name = "warmup_cache"
version = "0.1.0"
enableArtifactCache = true
defaultTargets = ["extraction.warmup_cache"]

[[lean_lib]]
name = "warmup_cache"
roots = ["extraction.warmup_cache"]

[[require]]
name = "Hax"
git.url = "https://github.com/cryspen/hax"
git.subDir = "hax-lib/proof-libs/lean"
rev = "main"
LAKEFILE

# Minimal extraction-shaped module so the warmup build matches benchmark layout.
mkdir -p extraction
echo 'import Hax' > extraction/warmup_cache.lean

# Download dependencies (Hax + Qq) and build. Uses -j for parallelism.
export LAKE_ARTIFACT_CACHE=true
export LAKE_CACHE_DIR
lake update
lake build extraction.warmup_cache -o "$WARMUP_DIR/warmup-root-mappings.jsonl"

echo "[lean-warmup] Done. Hax and Qq packages cached at $LAKE_PACKAGES_DIR"
