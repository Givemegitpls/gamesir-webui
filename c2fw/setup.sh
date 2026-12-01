#!/usr/bin/env bash
# One-time setup for the vendored Cyclone 2 firmware tooling.
#
# Fetches (both gitignored, not redistributed):
#   fw-re/jl-toolchain/   JieLi LLVM 20260730.1, sha256-pinned in get-toolchain.sh
#   fw-re/jl-uboot-tool/  kagaimiq/jl-uboot-tool, pinned commit (MIT)
# and creates:
#   fw-re/.jlpy/          Python venv with pyyaml, crcmod, pycryptodomex, tqdm
#
# Run as your user (not with sudo):
#   c2fw/setup.sh
#
# Network is needed only for the two missing pieces; re-running is safe and
# skips whatever already exists.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
FW=$HERE/fw-re

if [ ! -d "$FW/jl-toolchain" ]; then
  "$FW/get-toolchain.sh"
else
  echo "jl-toolchain: already present"
fi

if [ ! -d "$FW/jl-uboot-tool" ]; then
  "$FW/get-uboot-tool.sh"
else
  echo "jl-uboot-tool: already present"
fi

if [ ! -x "$FW/.jlpy/bin/python" ]; then
  python3 -m venv "$FW/.jlpy"
  if ! "$FW/.jlpy/bin/python" -m pip --version >/dev/null 2>&1; then
    "$FW/.jlpy/bin/python" -m ensurepip --upgrade
  fi
fi

install_deps() {  # INDEX (may be empty) -> install the four packages
  local index=$1
  if command -v uv >/dev/null 2>&1; then
    if [ -n "$index" ]; then
      uv pip install --python "$FW/.jlpy/bin/python" --index-url "$index" -r "$HERE/requirements.txt"
    else
      uv pip install --python "$FW/.jlpy/bin/python" -r "$HERE/requirements.txt"
    fi
  else
    if [ -n "$index" ]; then
      "$FW/.jlpy/bin/python" -m pip install --quiet --index-url "$index" -r "$HERE/requirements.txt"
    else
      "$FW/.jlpy/bin/python" -m pip install --quiet -r "$HERE/requirements.txt"
    fi
  fi
}

if ! "$FW/.jlpy/bin/python" - <<'EOF' >/dev/null 2>&1
import crcmod, yaml, tqdm
from Cryptodome.Cipher import AES  # noqa: F401
EOF
then
  if ! install_deps "${PIP_INDEX_URL:-}"; then
    echo "default PyPI failed; retrying via the Tsinghua mirror" >&2
    install_deps "https://pypi.tuna.tsinghua.edu.cn/simple"
  fi
else
  echo ".jlpy: deps already present"
fi

"$FW/.jlpy/bin/python" - <<'EOF'
import crcmod, yaml, tqdm
from Cryptodome.Cipher import AES  # noqa: F401
print("c2fw ready: toolchain + jl-uboot-tool + python deps")
EOF
