#!/usr/bin/env python3
"""Вытащить прошивки GameSir T3XS из инсталлятора GameSir Connect.

Внутри `GameSir Connect Setup <ver>.exe` после основного payload лежат
несколько одиночных zip-фрагментов (по одному файлу в каждом). Скрипт находит
их по сигнатуре `PK\\x03\\x04`, режет по началам и распаковывает через `7z`.

Использование:
    python3 tools/extract-t3xs-fw.py                       # найдёт *.exe в корне репозитория
    python3 tools/extract-t3xs-fw.py --exe path/to/setup.exe --out firmware/t3xs-40.41

Ничего не пишет в устройство: это только работа с файлом инсталлятора.
"""
from __future__ import annotations

import argparse
import hashlib
import pathlib
import re
import subprocess
import sys
import tempfile

SIG = b"PK\x03\x04"
EOCD = b"PK\x05\x06"

# Проверенные смещения для "GameSir Connect Setup 1.14.5.exe" (см. README рядом
# с образами). Если сигнатуры найдутся не там — скрипт откажется работать.
KNOWN_OFFSETS = (92976008, 93187040, 93280507, 93565313)


def find_offsets(data: bytes) -> tuple[int, ...]:
    offs = tuple(m.start() for m in re.finditer(re.escape(SIG), data))
    if not offs:
        raise SystemExit("сигнатуры zip не найдены — вероятно, это другой инсталлятор")
    return offs


def extract(exe: pathlib.Path, out: pathlib.Path, force_known: bool) -> None:
    data = exe.read_bytes()
    offs = find_offsets(data)
    if force_known and offs != KNOWN_OFFSETS:
        print(f"смещения не совпали с проверенными: {offs}", file=sys.stderr)
        print(f"ожидались: {KNOWN_OFFSETS}", file=sys.stderr)
        raise SystemExit(2)

    eocd = data.rfind(EOCD)
    if eocd < 0:
        raise SystemExit("не найден EOCD zip")
    end = eocd + 22

    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tdir = pathlib.Path(tmp)
        for i, start in enumerate(offs):
            stop = offs[i + 1] if i + 1 < len(offs) else end
            chunk = tdir / f"chunk{i}.zip"
            chunk.write_bytes(data[start:stop])
            before = {p.name for p in out.iterdir()} if out.is_dir() else set()
            res = subprocess.run(
                ["7z", "x", "-y", f"-o{out}", str(chunk)],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            )
            after = {p.name for p in out.iterdir()}
            print(f"chunk{i}: {stop - start} Б -> {', '.join(sorted(after - before)) or 'ничего'}")
            if res.returncode not in (0, 1):  # 1 = warnings (data after archive)
                print(res.stdout, file=sys.stderr)

    sums = out / "SHA256SUMS"
    lines = []
    for f in sorted(out.iterdir()):
        if f.name == "SHA256SUMS":
            continue
        lines.append(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}")
    sums.write_text("\n".join(lines) + "\n")
    print(f"\n{sums}:\n" + sums.read_text())


def main() -> None:
    root = pathlib.Path(__file__).resolve().parent.parent
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--exe", type=pathlib.Path, help="инсталлятор GameSir Connect")
    ap.add_argument("--out", type=pathlib.Path, default=root / "firmware/t3xs-40.41")
    ap.add_argument("--any-offsets", action="store_true",
                    help="не сверять смещения с проверенными (другая версия инсталлятора)")
    args = ap.parse_args()

    exe = args.exe
    if exe is None:
        candidates = sorted(root.glob("*Setup*.exe")) + sorted(root.glob("*.exe"))
        if not candidates:
            raise SystemExit("инсталлятор не найден, укажи --exe")
        exe = candidates[0]
    print(f"инсталлятор: {exe} ({exe.stat().st_size} Б)")
    extract(exe, args.out, force_known=not args.any_offsets)


if __name__ == "__main__":
    main()
