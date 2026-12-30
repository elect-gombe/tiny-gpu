#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""shot.py PORT OUT.png: what is on the guest's screen (view.py)"""
import struct, sys, urllib.request, zlib
b = urllib.request.urlopen(f"http://127.0.0.1:{sys.argv[1]}/f?0", timeout=5).read(); rows = b""; n = {}
for y in range(480):
    r = bytearray(b"\0")
    for x in range(640): c = b[1280 * y + 2 * x] | b[1280 * y + 2 * x + 1] << 8; n[c] = n.get(c, 0) + 1; r += bytes(((c >> 11) * 255 // 31, (c >> 5 & 63) * 255 // 63, (c & 31) * 255 // 31))
    rows += r
k = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
open(sys.argv[2], "wb").write(b"\x89PNG\r\n\x1a\n" + k(b"IHDR", struct.pack(">IIBBBBB", 640, 480, 8, 2, 0, 0, 0)) + k(b"IDAT", zlib.compress(rows)) + k(b"IEND", b"")); print(sys.argv[2].split("/")[-1], len(n), "colours")
