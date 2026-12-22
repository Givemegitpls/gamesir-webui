#!/usr/bin/env bash
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
IMAGE=c2-recovery-zero-build
MOUNTS=()
SDK_ENV=/opt/pico-sdk

# An explicit checkout is allowed, but the image defaults to official pico-sdk 2.1.1.
if [[ -n "${PICO_SDK_PATH:-}" ]]; then
  SDK=$(realpath "$PICO_SDK_PATH")
  if [[ ! -f "$SDK/external/pico_sdk_import.cmake" ]]; then
    echo "PICO_SDK_PATH is not a pico-sdk checkout: $SDK" >&2
    exit 1
  fi
  MOUNTS=(-v "$SDK:/pico-sdk:ro")
  SDK_ENV=/pico-sdk
fi

# Build dependencies are cached in the image; host needs only Docker.
rm -rf "$HERE/build"
docker build --network host -t "$IMAGE" "$HERE"
docker run --rm --network host \
  --user "$(id -u):$(id -g)" \
  -e HOME=/tmp \
  -e PICO_SDK_PATH="$SDK_ENV" \
  "${MOUNTS[@]}" \
  -v "$HERE:/src" \
  -w /src \
  "$IMAGE" \
  bash -lc 'cmake -S . -B build -G "Unix Makefiles" -DCMAKE_BUILD_TYPE=Release && cmake --build build'

printf '\nUF2: %s\n' "$HERE/build/recovery_zero.uf2"
sha256sum "$HERE/build/recovery_zero.uf2"
