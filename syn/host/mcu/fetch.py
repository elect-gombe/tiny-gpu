#!/usr/bin/env python3
"""fetch.py PORT FB.hex [SECONDS, default 30] [RAW]: a running standalone.c (MCU): its reports, and one picture, compared line by line (a few bytes at the start may get lost on the way)"""
import os, re, select, sys, termios, time
f = os.open(sys.argv[1], os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK); a = termios.tcgetattr(f)
a[0] = a[1] = a[3] = 0; a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL; a[4] = a[5] = termios.B115200; termios.tcsetattr(f, termios.TCSANOW, a); termios.tcflush(f, termios.TCIOFLUSH)
R = b"".join(int(x, 16).to_bytes(2, "little") for x in open(sys.argv[2]).read().split()); secs = float(sys.argv[3] if len(sys.argv) > 3 else 30); t0 = time.time(); b = b""; i = -1
while time.time() < t0 + 40 and (i < 0 or len(b) < i + 4 + len(R)) or time.time() < t0 + secs:
    if i < 0 and time.time() > t0 + secs / 2:                 # (first the reports alone)
        try: os.write(f, b"\0" * 64)
        except BlockingIOError: pass
    if select.select([f], [], [], .02)[0]: b += os.read(f, 65536)
    if i < 0: i = b.find(b"PIC\n")
if len(sys.argv) > 4: open(sys.argv[4], "wb").write(b)
S = [[int(x, 16) for x in m.groups()] for m in re.finditer(rb"frm  (\w{8}) (\w{8}) (\w{8}) (\w{8}) (\w{8})", b)]
if S: n = S[-1][0] - S[0][0]; w = S[-1][1] - S[0][1]; t = [23 * (s[3] + s[4]) for s in S]; print(f"frames {S[0][0]}..{S[-1][0]}: {n - w} of {n} right; cycles {min(t)}..{max(t)}")
if i < 0: sys.exit("no picture")
p = b[i + 4:]; bad = []; last = 0; W = 640; lost = 0
for y in range(240):
    k = y * W; c = min(((sum(u != v for u, v in zip(p[k + s: k + s + W], R[k: k + W])) + (W if len(p[k + s: k + s + W]) < W else 0), abs(s - last), s) for s in range(max(-k, last - 24), last + 25)))
    if c[0] > 200: lost += 1; continue
    last = c[2]; q = p[k + last: k + last + W]; bad += [(y, x, q[2 * x] | q[2 * x + 1] << 8, R[k + 2 * x] | R[k + 2 * x + 1] << 8) for x in range(320) if q[2 * x: 2 * x + 2] != R[k + 2 * x: k + 2 * x + 2]]
print(f"picture: {len(bad)} pixels differ in {240 - lost} lines ({lost} lines not received whole)"); print(" ".join(f"{y},{x}:{g:04x}/{w:04x}" for y, x, g, w in bad[:12]))
