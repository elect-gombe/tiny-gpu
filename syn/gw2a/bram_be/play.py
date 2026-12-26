"""sends 512 steps to top.v on the board (PORT), returns what its three RAMs read (lists of 512 words)"""
import os, sys, termios, select, time, struct
import glob
P = os.environ.get("PORT") or sorted(glob.glob("/dev/cu.usbserial-*"))[-1]
class B:
    def __init__(s):
        s.f = f = os.open(P, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK); a = termios.tcgetattr(f); a[0] = a[1] = a[3] = 0; a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL; a[4] = a[5] = termios.B115200
        termios.tcsetattr(f, termios.TCSANOW, a); t = time.time()
        while time.time() - t < .5:
            if select.select([f], [], [], .05)[0]: x = os.read(f, 8192)
    def play(s, st):
        assert len(st) <= 512; st = st + [NOP] * (512 - len(st)); d = b"".join(struct.pack("<Q", x) for x in st); k = 0; buf = b""
        while k < 4096:
            select.select([], [s.f], [], 1); k += os.write(s.f, d[k:k + 512])
        t = time.time()
        while len(buf) < 6144 and time.time() - t < 5:
            if select.select([s.f], [], [], .1)[0]: buf += os.read(s.f, 8192)
        if len(buf) != 6144: raise SystemExit("got %d bytes" % len(buf))
        w = struct.unpack("<1536I", buf); return w[:512], w[512:1024], w[1024:]
NOP = 0
def step(wa=None, be=15, d=0, ra=None, par=0): return d | (wa or 0) << 32 | (ra or 0) << 41 | (be << 50 | 1 << 54 if wa is not None else 0) | (1 << 55 if ra is not None else 0) | par << 56
