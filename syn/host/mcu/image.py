#!/usr/bin/env python3
"""The flash's contents for boot.S and standalone.c: image.py PROGRAM.hex.bin FRAME.hex FB.hex OUT      -> OUT.bin (to byte 0x100000 of the flash), OUT.hex (words, tb_host.v)
FRAME.hex: the SDRAM's words as run_spvf.py writes them, zeros left out: gaps of up to 16384 words are filled with zeros, longer ones stay as they are.
FB.hex: the picture that has to come out (of a simulation); only its sum goes in.
At 0x100000: mark, length, program; at 0x100800: for each piece {bursts of 8 words (bit 31: all zeros, no words follow), address, words}, 0, sum of the pieces (2 words), sum of the picture (2 words)"""
import struct, sys
b = open(sys.argv[1], "rb").read(); b += b"\0" * (-len(b) % 4); prog = list(struct.unpack(f"<{len(b) // 4}I", b)); m = {}; at = 0
for x in open(sys.argv[2]).read().split():
    if x[0] == "@": at = int(x[1:], 16)
    else: m[at] = int(x, 16); at += 1
used = sorted({a >> 3 for a in m}); out = [0x52563230, len(prog), *prog]; assert len(out) <= 512; out += [0xFFFFFFFF] * (512 - len(out)); k = 0; words = zeros = 0
while k < len(used):
    j = k
    while j + 1 < len(used) and used[j + 1] == used[j] + 1: j += 1
    out += [j - k + 1, used[k] * 8, *(m.get(a, 0) for a in range(used[k] * 8, used[j] * 8 + 8))]; words += 8 * (j - k + 1)
    if j + 1 < len(used) and (g := used[j + 1] - used[j] - 1) <= 2048: out += [1 << 31 | g, used[j] * 8 + 8]; zeros += 8 * g
    k = j + 1
def total(ws):
    a = b = 0
    for w in ws: a = a + w & 0xFFFFFFFF; b = b + a & 0xFFFFFFFF
    return a, b
px = [int(x, 16) for x in open(sys.argv[3]).read().split()]; assert len(px) == 320 * 240
out += [0, *total(out[512:]), *total(px[i] | px[i + 1] << 16 for i in range(0, len(px), 2))]
open(sys.argv[4] + ".bin", "wb").write(struct.pack(f">{len(out)}I", *out)); open(sys.argv[4] + ".hex", "w").write("\n".join(f"{x:08x}" for x in out) + "\n")
print(f"{4 * len(out)} bytes: program {len(prog)} words, data {words} words, {zeros} more are zeros")
