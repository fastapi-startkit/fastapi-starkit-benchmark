#!/bin/bash
# Prepares an Ubuntu 24.04 machine. Usage: scripts/setup.sh server|client
# The server also needs a copy of the Xito repository in build/xito. Uses sudo if not root.
set -euo pipefail
cd "$(dirname "$0")/.."
UV=0.14.0 RUST=1.100.1 PYTHON=3.15.2
WRK=4.2.0
WRK2=44a94c17d8e6a0bac8559b53da76848e430cb7a7
as_root() { if [ "$(id -u)" = 0 ]; then "$@"; else sudo "$@"; fi; }
export DEBIAN_FRONTEND=noninteractive
as_root apt-get update -q
as_root apt-get install -yq --no-install-recommends \
  ca-certificates curl g++ git libssl-dev make python3 unzip util-linux zlib1g-dev
mkdir -p build

server() {
  (cd build/xito && scripts/setup.sh)
  cp apps/xito/app.codon build/xito/bench_app.codon
  (cd build/xito && .codon/bin/codon build -release -o ../bench-xito bench_app.codon)
  curl -LsSf "https://astral.sh/uv/$UV/install.sh" | env UV_INSTALL_DIR="$PWD/build/uv" UV_NO_MODIFY_PATH=1 sh
  for app in starlette fastapi fastapi-startkit; do
    build/uv/uv venv -q --clear --python "$PYTHON" "build/venv/$app"
    build/uv/uv pip install -q --python "build/venv/$app/bin/python" -r "apps/$app/requirements.txt"
  done
  export CARGO_HOME="$PWD/build/cargo" RUSTUP_HOME="$PWD/build/rustup"
  curl -LsSf https://sh.rustup.rs | sh -s -- -yq --no-modify-path --profile minimal --default-toolchain "$RUST"
  for app in axum laravel; do
    build/cargo/bin/cargo build -q --release --locked --manifest-path "apps/$app/Cargo.toml" --target-dir "build/$app"
  done
}

client() {
  # wrk finds the maximum throughput. wrk2 measures latency at a fixed rate.
  [ -d build/wrk ] || git -c advice.detachedHead=false clone -q --depth 1 --branch "$WRK" https://github.com/wg/wrk build/wrk
  [ -d build/wrk2 ] || git clone -q https://github.com/giltene/wrk2 build/wrk2
  git -C build/wrk2 checkout -q "$WRK2"
  make -C build/wrk -j"$(nproc)" >build/wrk.log 2>&1 || { tail build/wrk.log; exit 1; }
  # wrk2 bundles a LuaJIT that needs memory at low addresses, so use the newer one from wrk.
  make -C build/wrk2 -j"$(nproc)" LDIR="$PWD"/build/wrk/obj/LuaJIT-2.1/src \
    CC="gcc -DluaL_reg=luaL_Reg" wrk >build/wrk2.log 2>&1 || { tail build/wrk2.log; exit 1; }
}

"$1"
echo "$1 ready"
