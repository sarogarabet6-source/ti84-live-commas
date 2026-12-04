"""Combine emulator screenshots (320x240 PNGs written by emutest.py) into one sheet."""
import sys, zlib, struct
from pathlib import Path

def read_png(p):
    d = Path(p).read_bytes(); i = 8; idat = b""
    while i < len(d):
        n, t = struct.unpack(">I4s", d[i:i+8]); body = d[i+8:i+8+n]
        if t == b"IHDR": w, h = struct.unpack(">II", body[:8])
        if t == b"IDAT": idat += body
        i += 12 + n
    raw = zlib.decompress(idat); rows = []
    for y in range(h):
        rows.append(raw[y*(w*3+1)+1:(y+1)*(w*3+1)])
    return w, h, rows

def main(outp, files, cols=3):
    imgs = [read_png(f) for f in files]
    w, h = imgs[0][0], imgs[0][1]; pad = 6
    rows_n = (len(imgs) + cols - 1) // cols
    W, H = cols*(w+pad)+pad, rows_n*(h+pad)+pad
    canvas = [bytearray(b"\x40" * (W*3)) for _ in range(H)]
    for k, (_, _, rows) in enumerate(imgs):
        ox, oy = pad + (k % cols)*(w+pad), pad + (k // cols)*(h+pad)
        for y in range(h):
            canvas[oy+y][ox*3:(ox+w)*3] = rows[y]
    raw = b"".join(b"\0" + bytes(r) for r in canvas)
    c = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    Path(outp).write_bytes(b"\x89PNG\r\n\x1a\n" + c(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
                           + c(b"IDAT", zlib.compress(raw, 6)) + c(b"IEND", b""))

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
