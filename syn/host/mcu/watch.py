#!/usr/bin/env python3
"""The board's serial line (standalone.c): [SEND=ser.bin] watch.py PORT [SECONDS, default 20] [FB.hex OUT.png]
SEND: first the program and the data for bootser.S (serial_image.py).
Prints what the board tells. With FB.hex: asks for the picture, compares all of its pixels, writes it to OUT.png (if Pillow is there)."""
import os, select, sys, termios, time
port, secs = sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 20; ref = sys.argv[3] if len(sys.argv) > 3 else None
f = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK); a = termios.tcgetattr(f)
a[0] = a[1] = a[3] = 0; a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL; a[4] = a[5] = termios.B115200; termios.tcsetattr(f, termios.TCSANOW, a); termios.tcflush(f, termios.TCIOFLUSH)
buf = b""; shown = 0
if os.environ.get("SEND"):
    d = open(os.environ["SEND"], "rb").read(); k = 0; t0 = time.time()
    while k < len(d):
        r, w, _ = select.select([f], [f], [], 1)
        if r: buf += os.read(f, 65536)
        if w: k += os.write(f, d[k: k + 1024])
    termios.tcdrain(f); print(f"{k} bytes sent in {time.time() - t0:.0f} s")
end = time.time() + secs; pic = -1; N = 240 * 160 * 4
while time.time() < end:
    if ref and pic < 0: os.write(f, b"\0" * 64)          # (seen between two frames)
    if select.select([f], [], [], .02)[0]:
        try: buf += os.read(f, 65536)
        except BlockingIOError: pass
    if ref and pic < 0 and (i := buf.find(b"PIC\n")) >= 0: pic = i + 4; end = time.time() + 20
    stop = len(buf) if pic < 0 else pic
    while (j := buf.find(b"\n", shown, stop)) >= 0: print(buf[shown: j].decode("latin1").strip()); shown = j + 1
    if pic >= 0 and len(buf) >= pic + N: break
if ref:
    if pic < 0 or len(buf) < pic + N: sys.exit(f"no whole picture: {0 if pic < 0 else len(buf) - pic} bytes")
    p = buf[pic: pic + N]; px = [p[k] | p[k + 1] << 8 for k in range(0, N, 2)]; r = [int(x, 16) for x in open(ref).read().split()]; bad = sum(x != y for x, y in zip(px, r)); print(f"picture: {len(px)} pixels, {bad} differ")
    if len(sys.argv) > 4:
        try:
            from PIL import Image; im = Image.new("RGB", (320, 240)); im.putdata([((x >> 11) * 255 // 31, (x >> 5 & 63) * 255 // 63, (x & 31) * 255 // 31) for x in px]); im.resize((640, 480), 0).save(sys.argv[4])
        except ImportError: print("no Pillow: no " + sys.argv[4])
    sys.exit(bad > 0)
