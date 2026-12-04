#!/usr/bin/env python3
"""ti84 - a small command-line link tool for the TI-84 Plus CE (USB, DUSB protocol).

Commands:
  info                     show model, OS version, memory, battery
  ls                       list variables / programs on the calculator
  send FILE... [--archive] send .8xp/.8x? files, or TI-BASIC .txt source (tokenized for you)
  build FILE.txt [-o OUT]  tokenize TI-BASIC source into a .8xp file (no calculator needed)
  watch FILE.txt           re-send a program every time you save the file
  screenshot [OUT.png]     save the calculator screen as a PNG
  install-comma            send the COMMA program (formats Ans as 1,234,567.89)

Protocol details follow libticalcs (tilibs) dusb_* sources.
"""
import argparse
import os
import struct
import sys
import time
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
TI_VID, TI_PID_CE = 0x0451, 0xE008

# ---------------------------------------------------------------- tokenizer

def _build_tokens():
    t = {}
    one = {
        "->": 0x04, "→": 0x04, "[": 0x06, "]": 0x07, "{": 0x08, "}": 0x09,
        "^-1": 0x0C, "⁻¹": 0x0C, "²": 0x0D, "^2": 0x0D, "³": 0x0F,
        "(": 0x10, ")": 0x11, "round(": 0x12, "pxl-Test(": 0x13, "augment(": 0x14,
        "max(": 0x19, "min(": 0x1A, "median(": 0x20, "randM(": 0x21, "mean(": 0x22,
        "solve(": 0x23, "seq(": 0x24, "fnInt(": 0x25, "nDeriv(": 0x26, "fMin(": 0x27,
        "fMax(": 0x28, " ": 0x29, '"': 0x2A, ",": 0x2B, "!": 0x2D,
        ".": 0x3A, "E": None, "ᴇ": 0x3B, " or ": 0x3C, " xor ": 0x3D, ":": 0x3E,
        "\n": 0x3F, " and ": 0x40, "θ": 0x5B, "theta": 0x5B, "prgm": 0x5F,
        "=": 0x6A, "<": 0x6B, ">": 0x6C, "<=": 0x6D, "≤": 0x6D, ">=": 0x6E, "≥": 0x6E,
        "!=": 0x6F, "≠": 0x6F, "+": 0x70, "-": 0x71, "Ans": 0x72, "Fix ": 0x73,
        "Float": 0x75, "*": 0x82, "/": 0x83, "ClrDraw": 0x85, "ZStandard": 0x86,
        "Text(": 0x93, "Line(": 0x9C, "Pt-On(": 0x9E, "Pt-Off(": 0x9F,
        "Pxl-On(": 0xA1, "Pxl-Off(": 0xA2, "Circle(": 0xA5, "rand": 0xAB,
        "pi": 0xAC, "π": 0xAC, "getKey": 0xAD, "'": 0xAE, "?": 0xAF, "~": 0xB0,
        "⁻": 0xB0, "int(": 0xB1, "abs(": 0xB2, "det(": 0xB3, "identity(": 0xB4,
        "dim(": 0xB5, "sum(": 0xB6, "prod(": 0xB7, "not(": 0xB8, "iPart(": 0xB9,
        "fPart(": 0xBA, "sqrt(": 0xBC, "√(": 0xBC, "ln(": 0xBE, "e^(": 0xBF,
        "log(": 0xC0, "10^(": 0xC1, "sin(": 0xC2, "cos(": 0xC4, "tan(": 0xC6,
        "If ": 0xCE, "Then": 0xCF, "Else": 0xD0, "While ": 0xD1, "Repeat ": 0xD2,
        "For(": 0xD3, "End": 0xD4, "Return": 0xD5, "Lbl ": 0xD6, "Goto ": 0xD7,
        "Pause ": 0xD8, "Pause": 0xD8, "Stop": 0xD9, "Input ": 0xDC, "Prompt ": 0xDD,
        "Disp ": 0xDE, "DispGraph": 0xDF, "Output(": 0xE0, "ClrHome": 0xE1,
        "Menu(": 0xE6, "^": 0xF0,
    }
    for k, v in one.items():
        if v is not None:
            t[k] = bytes([v])
    t["E"] = b"\x45"  # plain letter E; use ᴇ for scientific notation
    for c in "0123456789":
        t[c] = bytes([ord(c)])
    for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        t[c] = bytes([ord(c)])
    for i, n in enumerate("1234567890"):
        t[f"Str{n}"] = bytes([0xAA, i])
    for i in range(6):
        t[f"L{i+1}"] = bytes([0x5D, i])
        t["L" + "₁₂₃₄₅₆"[i]] = bytes([0x5D, i])
    for i, c in enumerate("ABCDEFGHIJ"):
        t[f"[{c}]"] = bytes([0x5C, i])
    for i in range(10):
        t[f"Y{(i + 1) % 10}"] = bytes([0x5E, 0x10 + i])
    two = {"randInt(": 0x0A, "sub(": 0x0C, "stdDev(": 0x0D, "inString(": 0x0F,
           "length(": 0x2B, "gcd(": 0x09, "lcm(": 0x08, "expr(": 0x2A}
    for k, v in two.items():
        t[k] = bytes([0xBB, v])
    low = "abcdefghijklmnopqrstuvwxyz"
    for i, c in enumerate(low):
        t[c] = bytes([0xBB, 0xB0 + i + (1 if i >= 11 else 0)])
    t["toString("] = b"\xEF\x97"
    t["Wait "] = b"\xEF\x96"
    t["ClockOn"] = b"\xEF\x0F"
    return t

TOKENS = _build_tokens()
_KEYS = sorted(TOKENS, key=len, reverse=True)
# inside "strings" only single characters are tokenized, so words stay words
_STR_KEYS = ["Ans"] + [k for k in _KEYS if len(k) == 1 and k not in "\n\""]


def tokenize(src: str) -> bytes:
    src = src.replace("\r\n", "\n").rstrip("\n")
    out, i, in_str, line = bytearray(), 0, False, 1
    while i < len(src):
        ch = src[i]
        if ch == "\n":
            out.append(0x3F); in_str = False; i += 1; line += 1; continue
        if ch == '"':
            out.append(0x2A); in_str = not in_str; i += 1; continue
        keys = _STR_KEYS if in_str else _KEYS
        for k in keys:
            if src.startswith(k, i):
                out += TOKENS[k]; i += len(k); break
        else:
            raise SystemExit(f"tokenize error: line {line}: can't tokenize {src[i:i+12]!r}")
    return bytes(out)

# ---------------------------------------------------------------- .8x? files

VAR_TYPES = {0x00: "Real", 0x01: "List", 0x02: "Matrix", 0x03: "Equation",
             0x04: "String", 0x05: "Program", 0x06: "Program (locked)",
             0x07: "Picture", 0x08: "GDB", 0x0B: "Window", 0x0C: "Complex",
             0x0D: "Complex list", 0x0F: "Window", 0x10: "RclWindow", 0x11: "TblSet",
             0x14: "App", 0x15: "AppVar", 0x17: "Group", 0x18: "Real (frac)",
             0x1A: "Image", 0x1B: "Exact complex", 0x1C: "Exact real", 0x1D: "Exact real",
             0x1E: "Exact real", 0x1F: "Exact real", 0x20: "Exact real", 0x21: "Real (frac)",
             0x23: "OS", 0x24: "App"}


def make_8xp(name: str, tokens: bytes, archived=False) -> bytes:
    data = struct.pack("<H", len(tokens)) + tokens
    nm = name.encode("ascii")[:8].ljust(8, b"\0")
    entry = struct.pack("<HHB", 13, len(data), 0x05) + nm + bytes([0, 0x80 if archived else 0]) \
        + struct.pack("<H", len(data)) + data
    comment = b"Created by ti84.py".ljust(42, b"\0")
    return b"**TI83F*\x1a\x0a\x00" + comment + struct.pack("<H", len(entry)) + entry \
        + struct.pack("<H", sum(entry) & 0xFFFF)


def parse_8x(blob: bytes):
    if not blob.startswith(b"**TI83F*"):
        raise SystemExit("not a TI-83+/84+ variable file (bad signature)")
    body_len = struct.unpack_from("<H", blob, 53)[0]
    p, end, out = 55, 55 + body_len, []
    while p < end:
        hlen, dlen, vtype = struct.unpack_from("<HHB", blob, p)
        name = blob[p + 5:p + 13].rstrip(b"\0")
        ver, flag = (blob[p + 13], blob[p + 14]) if hlen >= 13 else (0, 0)
        data = blob[p + 2 + hlen + 2: p + 2 + hlen + 2 + dlen]
        out.append(dict(name=name, type=vtype, version=ver, archived=bool(flag & 0x80), data=data))
        p += 2 + hlen + 2 + dlen
    return out


def program_name(path: Path) -> str:
    n = "".join(c for c in path.stem.upper() if c.isalnum())[:8]
    if not n or not n[0].isalpha():
        raise SystemExit(f"program name {n!r} must start with a letter (rename the file)")
    return n


def load_vars(path: Path, archive=False):
    if path.suffix.lower() == ".txt":
        toks = tokenize(path.read_text(encoding="utf-8"))
        return [dict(name=program_name(path).encode(), type=0x05, version=0,
                     archived=archive, data=struct.pack("<H", len(toks)) + toks)]
    vs = parse_8x(path.read_bytes())
    if archive:
        for v in vs:
            v["archived"] = True
    return vs

# ---------------------------------------------------------------- USB / DUSB

class CalcError(Exception):
    pass


class Calc:
    RAW_BUF_REQ, RAW_BUF_ALLOC, RAW_DATA, RAW_DATA_LAST, RAW_ACK = 1, 2, 3, 4, 5
    V_PING, V_PARM_REQ, V_PARM_DATA, V_DIR_REQ, V_VAR_HDR, V_RTS = 0x01, 0x07, 0x08, 0x09, 0x0A, 0x0B
    V_VAR_CNTS, V_MODE_SET = 0x0D, 0x12
    V_DATA_ACK, V_DELAY_ACK, V_EOT, V_ERROR = 0xAA00, 0xBB00, 0xDD00, 0xEE00

    def __init__(self, timeout_ms=5000):
        try:
            import usb.core, usb.util
            import libusb_package
        except ImportError:
            raise SystemExit("missing packages - run:  pip install pyusb libusb-package")
        backend = libusb_package.get_libusb1_backend()
        dev = usb.core.find(idVendor=TI_VID, idProduct=TI_PID_CE, backend=backend)
        if dev is None:
            raise SystemExit("No TI-84 Plus CE found. Plug it in, turn it on, and close TI Connect CE.")
        self.dev, self.timeout = dev, timeout_ms
        try:
            dev.set_configuration()
        except usb.core.USBError:
            pass
        try:
            intf = dev.get_active_configuration()[(0, 0)]
        except usb.core.USBError as e:
            if e.errno == 13:
                raise SystemExit("The calculator is busy: another program (usually TI Connect CE) "
                                 "has it open. Close that program and try again.")
            raise
        d = usb.util.ENDPOINT_OUT
        self.ep_out = usb.util.find_descriptor(intf, custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == d)
        self.ep_in = usb.util.find_descriptor(intf, custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) != d)
        self.maxlen = 1018
        self._rxbuf = b""
        self._handshake()

    def close(self):
        import usb.util
        try:
            usb.util.dispose_resources(self.dev)
        except Exception:
            pass

    # raw layer
    def _write(self, b):
        self.ep_out.write(b, self.timeout)

    def _read_exact(self, n):
        while len(self._rxbuf) < n:
            self._rxbuf += bytes(self.ep_in.read(4096, self.timeout))
        out, self._rxbuf = self._rxbuf[:n], self._rxbuf[n:]
        return out

    def raw_send(self, rtype, data=b""):
        self._write(struct.pack(">IB", len(data), rtype) + data)

    def raw_recv(self):
        size, rtype = struct.unpack(">IB", self._read_exact(5))
        return rtype, self._read_exact(size)

    def _recv_ack(self):
        while True:
            t, d = self.raw_recv()
            if t == self.RAW_BUF_REQ:          # calc renegotiating buffer size
                self.raw_send(self.RAW_BUF_ALLOC, d); continue
            if t != self.RAW_ACK:
                raise CalcError(f"expected ack, got raw packet type {t}")
            return

    # virtual layer
    def vsend(self, vtype, payload=b""):
        first = struct.pack(">IH", len(payload), vtype)
        room = self.maxlen - 6
        if len(payload) <= room:
            pkt = first + payload
            self.raw_send(self.RAW_DATA_LAST, pkt)
            if (len(pkt) + 5) % 64 == 0:
                self._write(b"")              # zero-length packet workaround (from libticalcs)
            self._recv_ack(); return
        self.raw_send(self.RAW_DATA, first + payload[:room]); self._recv_ack()
        off = room
        while off < len(payload):
            chunk = payload[off:off + self.maxlen]; off += len(chunk)
            last = off >= len(payload)
            self.raw_send(self.RAW_DATA_LAST if last else self.RAW_DATA, chunk)
            if last and (len(chunk) + 5) % 64 == 0:
                self._write(b"")
            self._recv_ack()

    def vrecv(self):
        while True:
            vtype, buf = None, b""
            while True:
                t, d = self.raw_recv()
                if t not in (self.RAW_DATA, self.RAW_DATA_LAST):
                    raise CalcError(f"unexpected raw packet type {t}")
                if vtype is None:
                    _, vtype = struct.unpack(">IH", d[:6]); d = d[6:]
                buf += d
                self.raw_send(self.RAW_ACK, b"\xE0\x00")
                if t == self.RAW_DATA_LAST:
                    break
            if vtype == self.V_DELAY_ACK:
                time.sleep(0.1); continue
            if vtype == self.V_ERROR:
                code = struct.unpack(">H", buf[:2])[0] if len(buf) >= 2 else -1
                raise CalcError(f"calculator reported error 0x{code:04X}")
            return vtype, buf

    def expect(self, vtype):
        t, d = self.vrecv()
        if t != vtype:
            raise CalcError(f"expected packet 0x{vtype:04X}, got 0x{t:04X}")
        return d

    def _handshake(self):
        self.raw_send(self.RAW_BUF_REQ, struct.pack(">I", 1024))
        t, d = self.raw_recv()
        if t != self.RAW_BUF_ALLOC:
            raise CalcError("buffer size negotiation failed")
        self.maxlen = min(struct.unpack(">I", d)[0], 1018)
        self.vsend(self.V_PING, struct.pack(">5H", 3, 1, 0, 0, 0x07D0))  # DUSB_MODE_NORMAL
        self.expect(self.V_MODE_SET)

    # commands
    def params(self, pids):
        self.vsend(self.V_PARM_REQ, struct.pack(">H", len(pids)) + b"".join(struct.pack(">H", p) for p in pids))
        d = self.expect(self.V_PARM_DATA)
        n, j, out = struct.unpack_from(">H", d)[0], 2, {}
        for _ in range(n):
            pid, bad = struct.unpack_from(">HB", d, j); j += 3
            if bad:
                out[pid] = None; continue
            size = struct.unpack_from(">H", d, j)[0]; j += 2
            out[pid] = d[j:j + size]; j += size
        return out

    def dirlist(self):
        aids = [0x01, 0x02, 0x03]  # size, type, archived
        self.vsend(self.V_DIR_REQ, struct.pack(">I", len(aids)) + b"".join(struct.pack(">H", a) for a in aids)
                   + b"\x00\x01\x00\x01\x00\x01\x01")
        out = []
        while True:
            t, d = self.vrecv()
            if t == self.V_EOT:
                return out
            if t != self.V_VAR_HDR:
                raise CalcError(f"unexpected packet 0x{t:04X} in dir listing")
            j, fl = 1, d[0]
            if fl: j += fl + 1
            nl = d[j]; j += 1
            name = d[j:j + nl]; j += nl + 1
            na = struct.unpack_from(">H", d, j)[0]; j += 2
            attrs = {}
            for _ in range(na):
                aid, bad = struct.unpack_from(">HB", d, j); j += 3
                if bad: continue
                sz = struct.unpack_from(">H", d, j)[0]; j += 2
                attrs[aid] = d[j:j + sz]; j += sz
            out.append(dict(name=name, size=struct.unpack(">I", attrs.get(1, b"\0" * 4))[0],
                            type=attrs.get(2, b"\0" * 4)[3], archived=bool(attrs.get(3, b"\0")[0])))

    def send_var(self, v):
        name, data = v["name"], v["data"]
        attrs = [(0x02, bytes([0xF0, 0x0F, 0x00, v["type"]])),
                 (0x03, bytes([1 if v["archived"] else 0])),
                 (0x08, bytes([0, 0, 0, v["version"]]))]
        p = b"\x00" + bytes([len(name)]) + name + b"\x00" + struct.pack(">I", len(data)) + b"\x01" \
            + struct.pack(">H", len(attrs)) + b"".join(struct.pack(">HH", a, len(x)) + x for a, x in attrs)
        self.vsend(self.V_RTS, p)
        self.expect(self.V_DATA_ACK)
        self.vsend(self.V_VAR_CNTS, data)
        self.expect(self.V_DATA_ACK)
        self.vsend(self.V_EOT)
        time.sleep(0.05)

    def get_var(self, name: bytes, vtype: int):
        """Receive a variable; returns dict like load_vars() entries."""
        aids = [0x03, 0x08, 0x01]  # archived, version, size
        attrs = [(0x11, bytes([0xF0, 0x07, 0x00, vtype]))]
        p = b"\x00" + bytes([len(name)]) + name + b"\x00" + b"\x01\xFF\xFF\xFF\xFF" \
            + struct.pack(">H", len(aids)) + b"".join(struct.pack(">H", a) for a in aids) \
            + struct.pack(">H", len(attrs)) + b"".join(struct.pack(">HH", a, len(x)) + x for a, x in attrs) \
            + b"\x00\x00"
        self.vsend(0x000C, p)  # VAR_REQ
        hdr = self.expect(self.V_VAR_HDR)
        j = 1 + (hdr[0] + 1 if hdr[0] else 0)
        j += 1 + hdr[j] + 1
        na = struct.unpack_from(">H", hdr, j)[0]; j += 2
        got = {}
        for _ in range(na):
            aid, bad = struct.unpack_from(">HB", hdr, j); j += 3
            if bad: continue
            sz = struct.unpack_from(">H", hdr, j)[0]; j += 2
            got[aid] = hdr[j:j + sz]; j += sz
        data = self.expect(self.V_VAR_CNTS)
        return dict(name=name, type=vtype, version=got.get(0x08, b"\0" * 4)[-1],
                    archived=bool(got.get(0x03, b"\0")[0]), data=data)

    def delete_var(self, name: bytes, vtype: int):
        attr = struct.pack(">HH", 0x11, 4) + bytes([0xF0, 0x0B, 0x00, vtype])
        p = b"\x00" + bytes([len(name)]) + name + b"\x00" + struct.pack(">H", 1) + attr \
            + b"\x01" + b"\x00" + b"\x00" + b"\x00\x00"
        self.vsend(0x0010, p)  # MODIF_VAR with empty destination = delete
        self.expect(self.V_DATA_ACK)

    def key(self, code: int, delay=0.2):
        """Press a key remotely (TI-OS kXXX key code)."""
        self.vsend(0x0011, b"\x00\x00\x03" + struct.pack(">H", code))
        self.expect(self.V_DATA_ACK)
        time.sleep(delay)

    def run_program(self, name: str):
        """Start a program by driving the keypad: CLEAR, PRGM, pick it, ENTER."""
        progs = sorted(name_str(v["name"]) for v in self.dirlist() if v["type"] in (5, 6))
        if name not in progs:
            raise CalcError(f"no program named {name} on the calculator")
        idx = progs.index(name)
        self.key(0x09); self.key(0x09)            # CLEAR twice
        self.key(0x2D, 0.5)                       # PRGM
        for _ in range(idx):
            self.key(0x04, 0.08)                  # down arrow
        self.key(0x05, 0.4)                       # ENTER pastes prgmNAME
        self.key(0x05, 0.2)                       # ENTER runs it

    def screenshot(self):
        self.vsend(self.V_PARM_REQ, b"\x00\x01\x00\x22")
        d = self.expect(self.V_PARM_DATA)
        px = d[7:]
        if len(px) != 320 * 240 * 2:
            raise CalcError(f"unexpected screenshot size {len(px)}")
        return px

# ---------------------------------------------------------------- helpers

def name_str(b: bytes) -> str:
    special = {0xAA: lambda i: f"Str{(i + 1) % 10}", 0x5D: lambda i: f"L{i + 1}",
               0x5C: lambda i: f"[{chr(65 + i)}]", 0x60: lambda i: f"Pic{(i + 1) % 10}",
               0x61: lambda i: f"GDB{(i + 1) % 10}", 0x5E: lambda i: f"Y{(i - 15) % 10}" if i >= 0x10 else f"eq{i:02X}",
               0x3C: lambda i: f"Image{(i + 1) % 10}"}
    if b and b[0] in special and len(b) >= 2:
        return special[b[0]](b[1])
    if b == b"\x72":
        return "Ans"
    if b == b"\x5B":
        return "θ"
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return "".join(chr(c) if 32 <= c < 127 else f"\\x{c:02X}" for c in b)


def rgb565_png(px: bytes, w=320, h=240) -> bytes:
    rows = bytearray()
    for y in range(h):
        rows.append(0)
        for x in range(w):
            v = px[2 * (y * w + x)] | (px[2 * (y * w + x) + 1] << 8)
            rows += bytes(((v >> 11 & 31) * 255 // 31, (v >> 5 & 63) * 255 // 63, (v & 31) * 255 // 31))
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) \
        + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b"")


def fmt_bytes(n):
    return f"{n:,} bytes ({n / 1024:,.1f} KB)"

# ---------------------------------------------------------------- commands

def cmd_info(a):
    c = Calc()
    P = c.params([0x02, 0x0B, 0x48, 0x09, 0x49, 0x0E, 0x11, 0x0D, 0x10, 0x2D, 0x2E, 0x2F, 0x5D])
    def u64(pid):
        v = P.get(pid); return int.from_bytes(v, "big") if v else None
    def ver(vpid, bpid):
        v, b = P.get(vpid), P.get(bpid)
        if not v: return "?"
        s = f"{v[1]}.{v[2]}.{v[3]}" if len(v) >= 4 else f"{v[1]}.{v[2]:02}"
        return s + (f".{int.from_bytes(b, 'big'):04}" if b else "")
    print(f"Model:        {(P.get(0x02) or b'TI-84 Plus CE').decode(errors='replace').rstrip(chr(0))}")
    print(f"OS version:   {ver(0x0B, 0x48)}")
    print(f"Boot version: {ver(0x09, 0x49)}")
    if u64(0x0E) is not None: print(f"Free RAM:     {fmt_bytes(u64(0x0E))}")
    if u64(0x11) is not None: print(f"Free archive: {fmt_bytes(u64(0x11))}")
    lvl = P.get(0x2E)
    if lvl: print(f"Battery:      {lvl[0]}%" +("  (charging/USB power)" if P.get(0x2F) and P[0x2F][0] else ""))
    if P.get(0x5D) is not None: print(f"Python:       {'yes' if P[0x5D][0] else 'no'}")


def cmd_ls(a):
    c = Calc()
    vs = sorted(c.dirlist(), key=lambda v: (VAR_TYPES.get(v["type"], ""), name_str(v["name"])))
    if not vs:
        print("(no variables)"); return
    w = max(len(name_str(v["name"])) for v in vs)
    print(f"{'NAME':<{w}}  {'TYPE':<16} {'SIZE':>8}  WHERE")
    for v in vs:
        print(f"{name_str(v['name']):<{w}}  {VAR_TYPES.get(v['type'], hex(v['type'])):<16} {v['size']:>8,}  "
              f"{'archive' if v['archived'] else 'RAM'}")
    print(f"\n{len(vs)} item(s)")


def _send_paths(c, paths, archive):
    for p in paths:
        for v in load_vars(Path(p), archive):
            c.send_var(v)
            print(f"  sent {name_str(v['name'])} ({VAR_TYPES.get(v['type'], hex(v['type']))}, "
                  f"{len(v['data']):,} bytes{', archived' if v['archived'] else ''})")


def cmd_send(a):
    vars_ = [load_vars(Path(p), a.archive) for p in a.files]  # validate/tokenize before connecting
    c = Calc()
    _send_paths(c, a.files, a.archive)
    print("Done.")


def cmd_build(a):
    src = Path(a.file)
    name = (a.name or program_name(src)).upper()
    out = Path(a.output) if a.output else src.with_suffix(".8xp")
    toks = tokenize(src.read_text(encoding="utf-8"))
    out.write_bytes(make_8xp(name, toks))
    print(f"wrote {out} (prgm{name}, {len(toks):,} token bytes)")


def cmd_watch(a):
    p = Path(a.file)
    last = None
    print(f"Watching {p} - save the file to re-send it. Ctrl+C to stop.")
    while True:
        try:
            m = p.stat().st_mtime
            if m != last:
                last = m
                try:
                    load_vars(p)  # tokenize first so errors don't need the calc
                    c = Calc()
                    try:
                        _send_paths(c, [p], False)
                    finally:
                        c.close()
                    print(time.strftime("  [%H:%M:%S] updated on calculator"))
                except (SystemExit, CalcError, Exception) as e:
                    print(f"  ! {e}")
            time.sleep(0.5)
        except KeyboardInterrupt:
            print("\nstopped"); return


def cmd_screenshot(a):
    out = Path(a.output or time.strftime("ti84-screen-%Y%m%d-%H%M%S.png"))
    out.write_bytes(rgb565_png(Calc().screenshot()))
    print(f"saved {out}")


EXT = {0x00: "8xn", 0x01: "8xl", 0x02: "8xm", 0x03: "8xy", 0x04: "8xs", 0x05: "8xp", 0x06: "8xp",
       0x07: "8xi", 0x08: "8xd", 0x0C: "8xc", 0x0D: "8xl", 0x15: "8xv", 0x17: "8xg", 0x1A: "8ca"}


def make_8x(v) -> bytes:
    nm = v["name"][:8].ljust(8, b"\0")
    entry = struct.pack("<HHB", 13, len(v["data"]), v["type"]) + nm \
        + bytes([v["version"], 0x80 if v["archived"] else 0]) + struct.pack("<H", len(v["data"])) + v["data"]
    return b"**TI83F*\x1a\x0a\x00" + b"Received by ti84.py".ljust(42, b"\0") \
        + struct.pack("<H", len(entry)) + entry + struct.pack("<H", sum(entry) & 0xFFFF)


def _find(c, name):
    for v in c.dirlist():
        if name_str(v["name"]) == name:
            return v
    raise CalcError(f"{name} not found on the calculator (names are case-sensitive; see `ti84 ls`)")


def cmd_get(a):
    c = Calc()
    for n in a.names:
        meta = _find(c, n)
        v = c.get_var(meta["name"], meta["type"])
        out = Path(a.dir or ".") / f"{n}.{EXT.get(v['type'], '8xv')}"
        out.write_bytes(make_8x(v))
        print(f"  saved {out} ({len(v['data']):,} bytes)")


def cmd_rm(a):
    c = Calc()
    for n in a.names:
        meta = _find(c, n)
        c.delete_var(meta["name"], meta["type"])
        print(f"  deleted {n}")


def cmd_run(a):
    name = a.name.upper().removeprefix("PRGM")
    Calc().run_program(name)
    print(f"started prgm{name}")


def cmd_dump_rom(a):
    """Copy the calculator's ROM (boot code + OS) to a file, for the CEmu emulator.
    Uses CEmu's official dumper program, which stores the ROM in ROMData AppVars."""
    out = Path(a.output)
    c = Calc()
    if not any(name_str(v["name"]).startswith("ROMData") for v in c.dirlist()):
        c.send_var(load_vars(HERE / "tools" / "DUMP.8xp")[0])
        print("sent dumper; running it on the calculator (takes about a minute)...")
        c.run_program("DUMP")
        time.sleep(5)
    while True:  # wait until the dumper finishes (all segments present, calc answers)
        try:
            if c is None:
                c = Calc()
            segs = {name_str(v["name"]): v for v in c.dirlist() if name_str(v["name"]).startswith("ROMData")}
            if "ROMData0" in segs:
                d0 = c.get_var(segs["ROMData0"]["name"], 0x15)["data"]
                ossize = int.from_bytes(d0[2:5], "little")
                need = ["ROMData0", "ROMData1"] + [f"ROMData{chr(65 + i)}" for i in range(ossize // 65512 + 1)]
                if all(n in segs for n in need):
                    break
        except (CalcError, Exception) as e:
            if isinstance(e, KeyboardInterrupt): raise
            if c is not None:
                c.close(); c = None
        time.sleep(3)
    rom = bytearray(b"\xFF" * 0x400000)
    for n in need[1:]:
        d = c.get_var(segs[n]["name"], 0x15)["data"][2:]
        loc = 0x3B0000 if n == "ROMData1" else 65512 * (ord(n[-1]) - 65)
        rom[loc:loc + len(d)] = d
        print(f"  got {n}")
    out.write_bytes(bytes(rom))
    print(f"saved {out} (OS size {ossize:,} bytes)")
    if not a.keep:
        for n in need:
            c.delete_var(segs[n]["name"], 0x15)
        c.delete_var(b"DUMP", 0x06)
        print("cleaned up ROMData AppVars and DUMP from the calculator")


def cmd_install_comma(a):
    srcs = [HERE / "programs" / "COMMA.txt", HERE / "programs" / "LIVECALC.txt"]
    c = Calc()
    _send_paths(c, srcs, a.archive)
    print("\nOn the calculator:\n"
          "  prgmLIVECALC  - calculator screen that adds commas live while you type\n"
          "                  (ENTER = answer, DEL = backspace, CLEAR = clear, MODE = quit)\n"
          "  prgmCOMMA     - formats Ans, e.g.  1234567.89:prgmCOMMA  ->  1,234,567.89")


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap =argparse.ArgumentParser(prog="ti84", description="Talk to a TI-84 Plus CE over USB.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("info", help="show calculator info").set_defaults(f=cmd_info)
    sub.add_parser("ls", help="list variables and programs").set_defaults(f=cmd_ls)
    s = sub.add_parser("send", help="send .8x? files or TI-BASIC .txt source")
    s.add_argument("files", nargs="+"); s.add_argument("--archive", action="store_true")
    s.set_defaults(f=cmd_send)
    s = sub.add_parser("build", help="tokenize a .txt program into .8xp")
    s.add_argument("file"); s.add_argument("-o", "--output"); s.add_argument("--name")
    s.set_defaults(f=cmd_build)
    s = sub.add_parser("watch", help="re-send a program each time it is saved")
    s.add_argument("file"); s.set_defaults(f=cmd_watch)
    s = sub.add_parser("screenshot", help="save the screen as PNG")
    s.add_argument("output", nargs="?"); s.set_defaults(f=cmd_screenshot)
    s = sub.add_parser("get", help="copy variables/programs from the calculator to .8x? files")
    s.add_argument("names", nargs="+"); s.add_argument("-d", "--dir"); s.set_defaults(f=cmd_get)
    s = sub.add_parser("rm", help="delete variables/programs on the calculator")
    s.add_argument("names", nargs="+"); s.set_defaults(f=cmd_rm)
    s = sub.add_parser("run", help="start a program (presses PRGM/ENTER for you)")
    s.add_argument("name"); s.set_defaults(f=cmd_run)
    s = sub.add_parser("dump-rom", help="copy the calculator ROM to a file for the CEmu emulator")
    s.add_argument("output"); s.add_argument("--keep", action="store_true"); s.set_defaults(f=cmd_dump_rom)
    s = sub.add_parser("install-comma", help="send the COMMA number-formatting program")
    s.add_argument("--archive", action="store_true"); s.set_defaults(f=cmd_install_comma)
    a = ap.parse_args()
    try:
        a.f(a)
    except CalcError as e:
        raise SystemExit(f"error: {e}")
    except Exception as e:
        if type(e).__name__ == "USBTimeoutError" or "timed out" in str(e).lower():
            raise SystemExit("error: calculator didn't answer (is it on and on the home screen?)")
        raise


if __name__ == "__main__":
    main()
