#!/usr/bin/env python3
"""anim_fetch.py PORT DIR K [K ..]: a running anim.c: the pictures of frames K over the serial line, against DIR/m<K>/model.npz (run_spvf.py NOSIM=1).
A tie: two triangles lie equally deep at a pixel, the model may then have the other one. SAVE=DIR2: the pictures as K.png"""
import os, select, sys, termios, time
import numpy as np
f = os.open(sys.argv[1], os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK); a = termios.tcgetattr(f)
a[0] = a[1] = a[3] = 0; a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL; a[4] = a[5] = termios.B115200; termios.tcsetattr(f, termios.TCSANOW, a); termios.tcflush(f, termios.TCIOFLUSH); rc = 0
H, W = np.load(f"{sys.argv[2]}/m{int(sys.argv[3]):03d}/model.npz")["cb"].shape; N = 2 * H * W
for k in map(int, sys.argv[3:]):
    time.sleep(.3); termios.tcflush(f, termios.TCIFLUSH); os.write(f, bytes(1200)); time.sleep(.12); os.write(f, b"\xff" * 8 + b"\0" + bytes([k])); b = b""; i = -1; t0 = time.time()
    while time.time() < t0 + 25 + N / 7500 and (i < 0 or len(b) < i + 4 + N):
        if select.select([f], [], [], .05)[0]: b += os.read(f, 65536)
        if i < 0: i = b.find(b"PIC\n")
    if i < 0 or len(b) < i + 4 + N: print(f"frame {k}: no whole picture", len(b), b[:60]); rc = 1; continue
    p = np.frombuffer(b[i + 4: i + 4 + N], "<u2").reshape(H, W); z = np.load(f"{sys.argv[2]}/m{k:03d}/model.npz"); d = p != z["cb"]; r = d & ~z["tie"]; rc |= bool(r.any())
    print(f"frame {k}: {d.sum()} pixels differ, {r.sum()} of them no ties", [(int(y), int(x), f"{p[y, x]:04x}/{z['cb'][y, x]:04x}") for y, x in np.argwhere(d)[:8]], flush=True)
    if os.environ.get("SAVE"):
        from PIL import Image; Image.fromarray(np.stack([(p >> 11) * 255 // 31, (p >> 5 & 63) * 255 // 63, (p & 31) * 255 // 31], -1).astype(np.uint8)).resize((640, 480), 0).save(f"{os.environ['SAVE']}/{k}.png")
sys.exit(rc)
