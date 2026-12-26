#!/usr/bin/env python3
"""serial_image.py IMAGE.hex OUT: what bootser.S and standalone.c (-DSERIAL=46) take over the serial line, from image.py's OUT.hex made with that program -> OUT.bin (watch.py sends it), OUT.hex (a byte a line, tb_host.v)"""
import struct, sys
w = [int(x, 16) for x in open(sys.argv[1]).read().split()]; n = w[1]; assert w[0] == 0x52563230 and n <= 448
pad = lambda k: b"\xff" * k + b"\0"; W = lambda ws: struct.pack(f">{len(ws)}I", *ws)
d = pad(64); k = 512                                         # (the pads: sync() of standalone.c)
while w[k]:
    if w[k] >> 31: d += W(w[k: k + 2]) + pad(32 + (w[k] & 0x7FFFFFFF) // 6); k += 2
    else: e = k + 2 + 8 * w[k]; d += W(w[k: e]); k = e
d += W(w[k:]); assert len(w) == k + 5
b = bytes(4) + struct.pack(">I", 0x253) + W(w[2: 2 + n] + [0] * (448 - n)) + 2 * d
open(sys.argv[2] + ".bin", "wb").write(b); open(sys.argv[2] + ".hex", "w").write("\n".join(f"{x:02x}" for x in b) + "\n"); print(len(b), "bytes,", round(len(b) / 11520), "s at 115200 baud")
