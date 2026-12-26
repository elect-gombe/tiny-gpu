#!/usr/bin/env python3
"""anim_speed.py PORT FRAMES SECONDS: a running anim.c sends a point a round: frames a second"""
import os, select, sys, termios, time
f = os.open(sys.argv[1], os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK); a = termios.tcgetattr(f); a[0] = a[1] = a[3] = 0; a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL; a[4] = a[5] = termios.B115200
termios.tcsetattr(f, termios.TCSANOW, a); time.sleep(.3); termios.tcflush(f, termios.TCIOFLUSH); t = []; e = time.time() + float(sys.argv[3])
while time.time() < e:
    if select.select([f], [], [], .01)[0]: t += [time.time()] * os.read(f, 100).count(b".")
if len(t) < 2: sys.exit("no two rounds seen")
print(f"{len(t) - 1} rounds, {int(sys.argv[2]) * (len(t) - 1) / (t[-1] - t[0]):.2f} frames a second")
