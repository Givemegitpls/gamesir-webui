# Vendored Cyclone 2 firmware tooling

The files in `fw-re/`, `tools/c2log.py`, `firmware/mkimage.py` and
`firmware/boards/dongle/image.json` come from
[`muhchaudhary/c2-open-firmware`](https://github.com/muhchaudhary/c2-open-firmware),
tag `v0.3.1`, commit `089341eeee9e7512370e854075eeb255a152ad47`, under the
Apache License 2.0 (`LICENSE` in this directory). They are kept here so the
BT/NS ABXY patch recipe in `../docs/stock-bt-abxy-patch.md` does not need a
second checkout.

What is **not** vendored and must be fetched by `setup.sh` (both are in
`.gitignore`):

- `fw-re/jl-toolchain/` — JieLi LLVM 20260730.1, downloaded by
  `fw-re/get-toolchain.sh` (the build needs it);
- `fw-re/jl-uboot-tool/` — kagaimiq's `jl-uboot-tool` (MIT) at a pinned commit,
  fetched by `fw-re/get-uboot-tool.sh` (the flasher needs it; it carries a
  JieLi USB loader blob, so it is not redistributed here);
- `fw-re/.jlpy/` — a Python venv with `pyyaml`, `crcmod`, `pycryptodomex`,
  `tqdm`, created by `setup.sh`.

Stock and patched firmware images are local data, not part of the source
tree: they live in `backups/` (also `.gitignore`).
