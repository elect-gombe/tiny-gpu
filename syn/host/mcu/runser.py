#!/usr/bin/env python3
"""runser.py PORT PROGRAM.hex.bin [SECONDS, default 5] (RVP=1: for rv_pipe): a small program to bootser.S's loader over the serial line, then what it prints until "end" """
import os, select, struct, sys, termios, time
b = open(sys.argv[2], "rb").read(); b += b"\0" * (-len(b) % 4); w = list(struct.unpack(f"<{len(b) // 4}I", b)); NP = 1024 if os.environ.get("RVP", "0") != "0" else 448; assert len(w) <= NP
f = os.open(sys.argv[1], os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK); a = termios.tcgetattr(f)
a[0] = a[1] = a[3] = 0; a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL; a[4] = a[5] = termios.B115200; termios.tcsetattr(f, termios.TCSANOW, a); termios.tcflush(f, termios.TCIOFLUSH)
d = bytes(4) + struct.pack(">I", 0x253) + struct.pack(f">{NP}I", *w, *[0] * (NP - len(w))); end = time.time() + 2 + float(sys.argv[3] if len(sys.argv) > 3 else 5); out = b""
while time.time() < end and b"end" not in out:
    r, x, _ = select.select([f], [f] if d else [], [], .1)
    if r: out += os.read(f, 65536)
    if x: d = d[os.write(f, d):]
print(out.decode("latin1").replace("\r", ""))
