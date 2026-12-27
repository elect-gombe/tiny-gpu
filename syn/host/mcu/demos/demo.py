#!/usr/bin/env python3
"""The demos of this folder (knot, terrain, waves, julia): build, model, board.
  demo.py build NAME OUT             NAME_ps.s / NAME.s -> a header; OUT/NAME.bin, what bootser.S takes over the serial line (and OUT/bootserw.hex for patch_net.py)
  demo.py model NAME OUT FRAME       the picture of that frame by the computer (the C code compiled for it, the GPU program in tools/spv/sim32.py) -> OUT/model.png
  demo.py board NAME OUT PORT        send OUT/NAME.bin to a board with the serial loader, take the picture on the screen, compare it with the model's, pixel by pixel
  demo.py bench NAME OUT PORT FS     (terrain, waves) the speed of the CPU's part alone and of the GPU's part alone, on the board; FS: the circuit with the serial loader
  demo.py prof NAME OUT [FRAMES]     (knot, terrain, waves; knot: the waits for the GPU do not count) where the CPU's cycles go: the program in ../rvprof.c, its cycles by function"""
import os, select, struct, subprocess, sys, termios, time
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, "../../../.."))
sys.path[:0] = [os.path.join(ROOT, p) for p in ("syn/host", "syn/host/mcu", "syn/host/mcu/cubes", "tools/spv", "sim")]
import gpuasm
from cubes import png
W, H = 640, 480
SIZE = 16384                             # what the demos' serial loader brings (END_PAGE 0x7F4; cubes.py's brings 8192)
ENV16 = dict(os.environ, RVP="1", MAXB=str(SIZE - 8))
RASTER = ("knot_ps.s", "knot_ps", "knot_ps.h")
PROGRAM = {"knot": RASTER, "terrain": RASTER, "waves": RASTER, "julia": ("julia.s", "julia_s", "julia_h.h")}
MARK = {"knot": b"knot", "terrain": b"terr", "waves": b"wave", "julia": b"juli"}


def headers(name, out):
    src, array, header = PROGRAM[name]
    open(f"{out}/{header}", "w").write(gpuasm.header(f"{HERE}/{src}", array))
    if name == "knot":                                   # its compute shaders
        open(f"{out}/knot_gpu.h", "w").write("".join(gpuasm.header(f"{HERE}/{p}.s", p) for p in ("knot_vs", "knot_setup")))


def build(name, out, bench=0):
    os.makedirs(out, exist_ok=True)
    headers(name, out)
    subprocess.run([f"{HERE}/../mk.sh", f"{HERE}/{name}.c", f"{out}/{name}.hex", "-I", out], env=ENV16, check=True) if not bench else subprocess.run([f"{HERE}/../mk.sh", f"{HERE}/{name}.c", f"{out}/{name}.hex", "-I", out, "-g", f"-DBENCH={bench}"], env=ENV16, check=True, capture_output=True)
    b = open(f"{out}/{name}.hex.bin", "rb").read(); size = len(b); assert size <= SIZE, f"{size} bytes: the serial loader brings {SIZE}"
    b += bytes(SIZE - len(b)); b = b"".join(b[i: i + 4][::-1] for i in range(0, SIZE, 4))     # (words, highest byte first)
    open(f"{out}/{name}.bin", "wb").write(bytes(64) + struct.pack(">I", 0x253) + b)
    subprocess.run([f"{HERE}/../mk.sh", f"{HERE}/../bootser.S", f"{out}/bootserw.hex", "-DEND_PAGE=0x7F4"], env=dict(os.environ, RVP="1"), check=True)
    print(f"program: {size} of {SIZE} bytes")


def host(name, out, *args, built=set()):
    if name not in built:
        built.add(name); subprocess.run(["cc", "-O2", "-DHOST", "-I", out, "-o", f"{out}/{name}_host", f"{HERE}/{name}.c"], check=True)
    return subprocess.run([f"{out}/{name}_host", *map(str, args)], capture_output=True, text=True, check=True).stdout.split()


def text(src, end=""):
    return "".join(l.split(";")[0].rstrip() + "\n" for l in open(f"{HERE}/{src}") if l.split(";")[0].strip()) + end


def knot_records(out, frame):
    """knot.c's records: the floor's from the C code, the knot's from knot_vs.s and knot_setup.s in sim32.py -> the records (32 words a pair), the texture, the background"""
    import sim32
    d = host("knot", out, frame); w = np.array([int(x, 16) for x in d], np.uint32)
    const, mesh, n = w[:16], w[16: 16 + 4096], int(d[16 + 4096]); w = w[17 + 4096:]
    floor, tex, clear = w[: 32 * n], w[32 * n: -1], int(w[-1])
    base = 0x140000; far = np.zeros(0x30000, np.uint32); far[: 4096] = mesh
    for src, slots in (("knot_vs.s", [("num", v) for v in const]), ("knot_setup.s", [])):
        m = sim32.Machine(sim32.parse(text(src)), np.zeros(32768, np.uint32), fp18=True, k138=dict(local=None, shared=0, slots=slots)); m.far = far
        m.run(512, {}, warp=512)
    on = far[0x20000 + 64: 0x20000 + 576] != 0x80007FFF
    knot = far[0x10000 + 64 * 32: 0x10000 + 576 * 32].reshape(512, 32)[on]
    return np.concatenate([floor, knot.ravel()]), tex, clear


def model_raster(name, out, frame):
    import run_spv as R
    from run_spv import S
    S.W, S.H = W, H; R.W, R.H = W, H
    if name == "knot":
        rec, tw, clear = knot_records(out, frame); n = len(rec) // 32
    else:
        d = host(name, out, frame); n = int(d[0]); words = np.array([int(x, 16) for x in d[1:]], np.uint32)
        rec, tw, clear = words[: 32 * n], words[32 * n: -1], int(words[-1])
    atlas = np.zeros((64, 128), np.uint32)                  # 16 x 8 tiles of 8 x 8, a word two texels
    for i, x in enumerate(tw):
        t, k = i >> 5, i & 31; y, c = (t >> 4) * 8 + (k >> 2), (t & 15) * 8 + (k & 3) * 2
        atlas[y, c], atlas[y, c + 1] = x & 0xFFFF, x >> 16
    s16 = lambda v: (int(v) + 0x8000 & 0xFFFF) - 0x8000
    draws = []
    for j in range(n):
        r = rec[32 * j: 32 * j + 32]; v = [(s16(r[13 + i] & 0xFFFF), s16(r[13 + i] >> 16)) for i in range(4)]
        for t, c in enumerate(((0, 1, 2), (0, 2, 3))):
            if t and v[3] == v[0]:
                continue
            p = [v[i] for i in c]; b = S.draw_box([x for x, _ in p], [y for _, y in p], int(r[12]) >> (31 - t) & 1)
            if b:
                tri = np.zeros(28, np.uint32); tri[:9] = r[:9] if t == 0 else r[17:26]
                draws.append(dict(b, org=p[0], tri=tri))

    class Sh:
        text_ = None
        info = dict(frame=0, slots=[], shared=0, local=None)
    Sh.text = text("knot_ps.s", "EXIT\n")
    R.RR.rgb565 = lambda *a: clear
    _, cb, tie, _, quads, _ = R.paint(Sh, draws, np.zeros(1024, np.uint32), np.zeros(1, np.uint32), np.tile(atlas, (4, 2)))
    print(f"frame {frame}: {n} pairs, {len(draws)} triangles, {quads} quads, {(cb != clear).sum()} pixels drawn, {tie.sum()} where two are equally deep")
    return cb.astype(np.uint16), tie


def model_julia(out, frame):
    import sim32
    fb = 0x400000 | 2 * 0x140000; pal = fb + 2 * 512 * 480           # sim32's Machine.far: what bit 22 reaches
    code = sim32.parse(text("julia.s")); far = np.zeros(512 * 480 + 72, np.uint32)
    for row in range(240):
        d = [int(x, 16) for x in host("julia", out, frame, row, fb, pal)] if row == 0 else d
        if row:                                                       # (only two of the constants depend on the row)
            d[2] = rows[row]; d[5] = fb + row * 2048
        else:
            rows = {r: int(host("julia", out, frame, r, fb, pal)[2], 16) for r in range(1, 240)}
            far[512 * 480:] = d[16:]
        m = sim32.Machine(code, np.zeros(32768, np.uint32), fp18=True, k138=dict(local=None, shared=0, slots=[("num", v) for v in d[:16]])); m.far = far        # (C[16 ..] are the launch's constants)
        m.run(320, {}, warp=320)
    img = far[: 512 * 480].reshape(480, 512)[:, :320].copy().view("<u2").reshape(480, 640)
    print(f"frame {frame}: {len(np.unique(img))} colours")
    return img, np.zeros(img.shape, bool)


def model(name, out, frame):
    cb, tie = model_julia(out, frame) if name == "julia" else model_raster(name, out, frame)
    png(cb, f"{out}/model.png")
    return cb, tie


def bench(name, out, port, circuit):
    assert name in ("terrain", "waves"), "bench: the demos whose CPU makes the triangles"
    for k, what in ((1, "CPU's part alone"), (2, "GPU's part alone")):
        build(name, out, k)
        f = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK); a = termios.tcgetattr(f)
        a[0] = a[1] = a[3] = 0; a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL; a[4] = a[5] = termios.B115200; termios.tcsetattr(f, termios.TCSANOW, a)
        subprocess.run([f"{HERE}/../prog.sh", "sram", circuit], capture_output=True, check=True)     # (the loader waits for a program again)
        termios.tcflush(f, termios.TCIOFLUSH); d = open(f"{out}/{name}.bin", "rb").read(); i = 0
        while i < len(d):
            if select.select([], [f], [], 1)[1]:
                i += os.write(f, d[i: i + 1024])
        buf = b""; marks = []; end = time.time() + 20; started = False
        while time.time() < end:
            if select.select([f], [], [], .02)[0]:
                buf += os.read(f, 4096)
            while b"\r\n" in buf:
                l, buf = buf.split(b"\r\n", 1)
                started = started or l.endswith(MARK[name])          # (lines of the program before may still arrive)
                if started and l.startswith(b"f "):
                    marks.append((time.time(), int(l.split()[1], 16), int(l.split()[2], 16)))
        os.close(f)
        if len(marks) < 3:
            sys.exit("no answer")
        a, b = marks[1], marks[-1]
        print(f"{name}: {what}: {(b[0] - a[0]) / (b[1] - a[1]) * 1000:.0f} ms a frame, {b[2]} pairs")


def prof(name, out, frames=8):
    import collections, glob
    build(name, out, 1)
    subprocess.run(["cc", "-O2", "-o", f"{out}/rvprof", f"{HERE}/../rvprof.c"], check=True)
    subprocess.run([f"{out}/rvprof", f"{out}/{name}.hex.bin", str(frames), f"{out}/prof.txt"], check=True)
    rows = [l.split() for l in open(f"{out}/prof.txt")]
    a2l = sorted(glob.glob(os.path.expanduser("~/.espressif/tools/riscv32-esp-elf/*/riscv32-esp-elf/bin/riscv32-esp-elf-addr2line")))[-1]
    names = subprocess.run([a2l, "-f", "-i", "-a", "-e", f"{out}/{name}.hex.elf"], input="".join(r[0] + "\n" for r in rows), capture_output=True, text=True, check=True).stdout.splitlines()
    first = {}                                                        # the innermost function at each address (inlined ones too)
    for i, l in enumerate(names):
        if l.startswith("0x"):
            first[int(l, 16)] = names[i + 1]
    tot = collections.defaultdict(lambda: [0] * 5)
    for r in rows:
        t = tot[first.get(int(r[0], 16), "?")]
        for i in range(5):
            t[i] += int(r[i + 1])
    s = [sum(t[i] for t in tot.values()) / frames for i in range(5)]
    print(f"{name}, a frame (mean of {frames}): {s[0] / 1e6:.2f} M cycles = {s[0] / 63e3:.0f} ms at 63 MHz, {s[1] / 1e6:.2f} M instructions, {s[0] / s[1]:.2f} cycles each; "
          f"cache misses: {s[2]:.0f} instructions, {s[3]:.0f} data; {s[4]:.0f} bursts to the SDRAM")
    print(f"  {'function':12} {'cycles':>7} {'ms':>5} {'instr. misses':>14} {'data misses':>12}")
    for k, t in sorted(tot.items(), key=lambda kv: -kv[1][0])[:12]:
        print(f"  {k:12} {100 * t[0] / frames / s[0]:6.1f}% {t[0] / frames / 63e3:5.1f} {t[2] / frames:14.0f} {t[3] / frames:12.0f}")


def board(name, out, port, wait=3.0):
    f = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK); a = termios.tcgetattr(f)
    a[0] = a[1] = a[3] = 0; a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL; a[4] = a[5] = termios.B115200; termios.tcsetattr(f, termios.TCSANOW, a); termios.tcflush(f, termios.TCIOFLUSH)
    buf = bytearray()

    def pump(t, stop=None):
        end = time.time() + t
        while time.time() < end:
            if select.select([f], [], [], .05)[0]:
                try:
                    buf.extend(os.read(f, 65536))
                except BlockingIOError:
                    pass
            if stop and stop():
                return True
        return False

    def send(d):
        k = 0
        while k < len(d):
            r, w, _ = select.select([f], [f], [], 1)
            if r:
                buf.extend(os.read(f, 65536))
            if w:
                k += os.write(f, d[k: k + 1024])
        termios.tcdrain(f)
    mark = MARK[name] + b"\r\n"
    send(open(f"{out}/{name}.bin", "rb").read())
    if not pump(10, lambda: mark in buf):
        sys.exit(f"the program did not start; the board said {bytes(buf[:80])!r}")
    t0 = time.time(); pump(wait)
    for l in bytes(buf).split(b"\r\n"):
        if l.startswith(b"f "):
            print(f"  {l.decode()}")
    marks = []                                                        # the speed: the times of the lines "f frame" (every 32 or 64 frames)
    buf.clear()
    while len(marks) < 2 and pump(20, lambda: b"f " in buf and b"\r\n" in buf[buf.find(b"f "):]):
        i = buf.find(b"f "); j = buf.find(b"\r\n", i); marks.append((time.time(), int(bytes(buf[i + 2: j]).split()[0], 16))); del buf[: j + 2]
    if len(marks) == 2:
        print(f"{(marks[1][1] - marks[0][1]) / (marks[1][0] - marks[0][0]):.1f} frames/s")
    buf.clear(); send(bytes(4000))          # (the program looks at the line once a frame: 0.35 s of start bits)

    def whole():
        i = buf.find(b"PIC ")
        if i < 0:
            return False
        j = buf.find(b"\r\n", i)
        return j >= 0 and len(buf) >= j + 2 + 2 * W * H
    if not pump(90, whole):
        sys.exit(f"no whole picture ({len(buf)} bytes)")
    i = buf.find(b"PIC "); j = buf.find(b"\r\n", i); frame, n = (int(x, 16) for x in bytes(buf[i + 4: j]).split())
    got = np.frombuffer(bytes(buf[j + 2: j + 2 + 2 * W * H]), "<u2").reshape(H, W)
    png(got, f"{out}/board.png"); np.save(f"{out}/board.npy", got)
    cb, tie = model(name, out, frame); bad = (got != cb) & ~tie
    print(f"board: frame {frame}; {bad.sum()} of {got.size} pixels differ from the model, ties left out ({((got != cb) & tie).sum()})")
    for y, x in np.argwhere(bad)[:6]:
        print(f"  {x}, {y}: board {got[y, x]:04x}, model {cb[y, x]:04x}")
    return int(bad.any())


if __name__ == "__main__":
    cmd, name, out = sys.argv[1], sys.argv[2], os.path.abspath(sys.argv[3])
    if cmd == "build":
        build(name, out)
    elif cmd == "model":
        model(name, out, int(sys.argv[4]))
    elif cmd == "bench":
        bench(name, out, sys.argv[4], sys.argv[5])
    elif cmd == "prof":
        prof(name, out, *map(int, sys.argv[4:5]))
    elif cmd == "board":
        sys.exit(board(name, out, sys.argv[4]))
