#!/usr/bin/env python3
"""flash_image.py NET.bin DATA.bin OUT.bin: the whole flash from byte 0 on: the circuit (Gowin's net.bin, beside net.fs), FF, from byte 0x100000 on what the loader boot.S takes (anim.py's or image.py's .bin).
One image, because the programmer writes a C binary to byte 0 whatever --spiaddr says. prog.sh flash OUT.bin"""
import sys
c, d = (open(p, "rb").read() for p in sys.argv[1:3]); A = 0x100000
assert b"\xa5\xc3" in c[:64] and len(c) <= A, "not a circuit"; assert d[:4] == b"RV20", "not a program for the loader"; assert A + len(d) <= 8 << 20, "more than 8 MB"
open(sys.argv[3], "wb").write(c + b"\xff" * (A - len(c)) + d); print(f"circuit {len(c)} bytes, data {len(d)} bytes, in all {A + len(d)}")
