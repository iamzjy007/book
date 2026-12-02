"""Rebuild a valid ZIP from local headers in a truncated archive."""
from __future__ import annotations

import argparse
import struct
import zlib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_SRC = ROOT / "published-pages.zip"
DEFAULT_DST = ROOT / "published-pages.recovered.zip"


def iter_local_entries(data: bytes):
    i = 0
    n = len(data)
    while i + 4 <= n:
        idx = data.find(b"PK\x03\x04", i)
        if idx < 0:
            break
        if idx + 30 > n:
            break
        (
            _sig,
            _ver,
            flags,
            method,
            _mtime,
            _mdate,
            crc,
            comp_size,
            uncomp_size,
            fn_len,
            extra_len,
        ) = struct.unpack_from("<IHHHHHIIIHH", data, idx)
        name_start = idx + 30
        name = data[name_start : name_start + fn_len].decode("utf-8", "replace")
        data_start = name_start + fn_len + extra_len
        end = data_start + comp_size
        if end > n:
            break
        blob = data[data_start:end]
        if method == 0:
            raw = blob
        elif method == 8:
            raw = zlib.decompress(blob, -zlib.MAX_WBITS)
        else:
            raise ValueError(f"{name}: unsupported method {method}")
        if len(raw) != uncomp_size and method != 0:
            pass
        yield name, raw
        i = end


def repair(src: Path, dst: Path) -> int:
    data = src.read_bytes()
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    count = 0
    with zipfile.ZipFile(dst, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, raw in iter_local_entries(data):
            zf.writestr(name, raw)
            count += 1
            if count % 1000 == 0:
                print(f"repacked {count} ...")
    return count


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--src", type=Path, default=DEFAULT_SRC)
    p.add_argument("--dst", type=Path, default=DEFAULT_DST)
    a = p.parse_args()
    n = repair(a.src, a.dst)
    print(f"done: {n} entries -> {a.dst}")


if __name__ == "__main__":
    main()