#!/usr/bin/env python3
"""anim_rounds.py PORT SECONDS: a running anim.c sums up all pictures again, round after round; prints how often each frame gave which sum (a frame with always the same one: the model has another triangle at a tie)"""
import collections, os, re, select, sys, termios, time
f = os.open(sys.argv[1], os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK); a = termios.tcgetattr(f)
a[0] = a[1] = a[3] = 0; a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL; a[4] = a[5] = termios.B115200; termios.tcsetattr(f, termios.TCSANOW, a); time.sleep(.3); termios.tcflush(f, termios.TCIOFLUSH)
end = time.time() + float(sys.argv[2]); c = collections.Counter(); rounds = 0; ts = []; n = 0
while time.time() < end:
    os.write(f, bytes(2400)); termios.tcdrain(f); os.write(f, b"\xff" * 8 + b"\0\xff"); b = b""; t0 = time.time()
    while b"anm" not in b or b.find(b"\n", b.find(b"anm")) < 0:
        if select.select([f], [], [], .05)[0]: b += os.read(f, 65536)
        if time.time() > t0 + 30: sys.exit(f"no answer: {b[:200]}")
    rounds += 1; n = int(re.search(rb"anm  (\w+)", b)[1], 16)
    for k, s in re.findall(rb"bad  (\w+) (\w+)", b): c[int(k, 16), s.decode()] += 1
print(f"{rounds} rounds of {n} frames");
for (k, s), m in sorted(c.items()): print(f"frame {k}: sum {s} {m} times")
