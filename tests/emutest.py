#!/usr/bin/env python3
"""Run COMMAKEY in the CEmu emulator (cemu-autotester) and save PNG screenshots.

usage: python tools/emutest.py ROM OUTDIR FILE.8x?... [--classic]

Each step presses some keys and saves OUTDIR/<nn>-<name>.png.
"""
import json, os, struct, subprocess, sys, zlib, shutil
from pathlib import Path

STEPS = [
    ("install",      ["action|launch"], 1500),
    ("typed",        list("1234567"), 300),
    ("plus",         ["+"] + list("8000"), 300),
    ("enter",        ["enter"], 800),
    ("decimal",      list("98765.4321"), 300),
    ("enter2",       ["enter"], 800),
    ("cursor-mid",   ["clear"] + list("123456") + ["left"] * 3, 300),
    ("del-mid",      ["del"], 300),
    ("type-mid",     list("9"), 300),
    ("enter3",       ["enter"], 800),
    ("negative",     ["clear", "(-)"] + list("5000000") + ["*", "2"], 300),
    ("enter4",       ["enter"], 800),
]


def png(rgba: bytes, w=320, h=240) -> bytes:
    rows = bytearray()
    for y in range(h):
        rows.append(0)
        for x in range(w):
            v = struct.unpack_from("<I", rgba, 4 * (y * w + x))[0]
            rows += bytes(((v >> 16) & 255, (v >> 8) & 255, v & 255))
    c = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return b"\x89PNG\r\n\x1a\n" + c(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) \
        + c(b"IDAT", zlib.compress(bytes(rows), 9)) + c(b"IEND", b"")


def png565(px: bytes, w=320, h=240) -> bytes:
    rgba = bytearray()
    for i in range(w * h):
        v = px[2 * i] | (px[2 * i + 1] << 8)
        r, g, b = (v >> 11 & 31) * 255 // 31, (v >> 5 & 63) * 255 // 63, (v & 31) * 255 // 31
        rgba += struct.pack("<I", (r << 16) | (g << 8) | b)
    return png(bytes(rgba), w, h)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    classic = "--classic" in sys.argv
    global STEPS
    for a in sys.argv:
        if a.startswith("--steps="):
            import ast
            STEPS = eval(Path(a[8:]).read_text())  # trusted local test file
    rom, out, files = Path(args[0]).resolve(), Path(args[1]).resolve(), [str(Path(f).resolve()) for f in args[2:]]
    out.mkdir(parents=True, exist_ok=True)
    seq, hashes = ["delay|1500"] + (["action|useClassic", "delay|500"] if classic else []), {}
    for n, (name, keys, wait) in enumerate(STEPS, 1):
        for k in keys:
            seq.append(k if "|" in k else f"key|{k}")
        seq += [f"delay|{wait}", f"hash|{n}"]
        hashes[str(n)] = {"description": f"{n:02d}-{name}", "start": "0xD40000", "size": 153600,
                          "expected_CRCs": ["0"]}
    cfg = {"rom": str(rom), "transfer_files": files, "target": {"name": "COMMAKEY", "isASM": False},
           "delay_after_key": 120, "sequence": seq, "hashes": hashes}
    (out / "test.json").write_text(json.dumps(cfg, indent=1))
    exe = shutil.which("cemu-autotester") or shutil.which("cemu-autotester.exe")
    r = subprocess.run([exe, "-d", "./test.json"], cwd=out, capture_output=True, text=True, timeout=600)
    for line in (r.stdout + r.stderr).splitlines():
        if "rror" in line or "passed" in line.lower():
            print(line.strip())
    # every checkpoint "fails" on purpose; its memory dump is the screen (RGB565)
    import re
    for f in sorted(out.glob("failure_hash*_dump.bin")):
        n = int(re.search(r"hash(\d+)_", f.name).group(1))
        name = STEPS[n - 1][0]
        (out / f"{n:02d}-{name}.png").write_bytes(png565(f.read_bytes()))
        f.unlink()
    print("screenshots in", out)


if __name__ == "__main__":
    main()
