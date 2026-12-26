#!/usr/bin/env python3
"""flashdump.py PORT OUT.bin [BYTES]: what flashdump.sv sends, checked against its two sums"""
import os, select, struct, sys, termios, time
port, out = sys.argv[1:3]; N = int(sys.argv[3], 0) if len(sys.argv) > 3 else 0x80000
f = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK); a = termios.tcgetattr(f)
a[0] = a[1] = a[3] = 0; a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL; a[4] = a[5] = termios.B115200; termios.tcsetattr(f, termios.TCSANOW, a); termios.tcflush(f, termios.TCIOFLUSH)
buf = bytearray(); os.write(f, b"\0"); t0 = last = time.time()
while (i := buf.find(b"DMP\n")) < 0 or len(buf) < i + 4 + N + 8:
    if select.select([f], [], [], .1)[0]: buf += os.read(f, 65536); last = time.time()
    elif time.time() - last > 3: sys.exit(f"silent after {len(buf)} bytes: {bytes(buf[:32])}")
d = bytes(buf[i + 4: i + 4 + N]); s = struct.unpack(">2I", buf[i + 4 + N: i + 12 + N]); x = y = 0
for w in struct.unpack(f">{N // 4}I", d): x = x + w & 0xFFFFFFFF; y = y + x & 0xFFFFFFFF
open(out, "wb").write(d); print(f"{N} bytes in {time.time() - t0:.1f} s, sums {'right' if (x, y) == s else 'WRONG'}, {sum(c != 255 for c in d)} bytes are not FF"); sys.exit((x, y) != s)
