#!/usr/bin/env python3
"""The demos of this folder (knot, terrain, waves, julia, mandel): build, model, board.
  demo.py build NAME OUT             NAME_ps.s / NAME.s -> a header; OUT/NAME.bin, what bootser.S takes over the serial line (and OUT/bootserw.hex for patch_net.py)
  demo.py model NAME OUT FRAME       the picture of that frame by the computer (the C code compiled for it, the GPU program in tools/spv/sim32.py) -> OUT/model.png
  demo.py board NAME OUT PORT        send OUT/NAME.bin to a board with the serial loader, take the picture on the screen, compare it with the model's, pixel by pixel
  demo.py watch NAME OUT PORT        the same with a board on which the demo runs already (started from the flash)
  (toon: PMD=model.pmd or .pmx; NOWAIT=1 with build: it does not wait for the screen, to measure how fast it is; SHADOW=1: the model throws a shadow on itself; SREC=1, SREC=2: for the circuit with that SREC;
   VMD=motion.vmd with SHADOW=1 SREC=2: it dances, COUNT=300 frames from FIRST=600 on, round and round)
  demo.py prof NAME OUT [FRAMES]     (knot, terrain, waves; the waits for the GPU do not count) where the CPU's cycles go: the program in ../rvprof.c, its cycles by function"""
import os, select, struct, subprocess, sys, termios, time
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, "../../../.."))
sys.path[:0] = [os.path.join(ROOT, p) for p in ("syn/host", "syn/host/mcu", "syn/host/mcu/cubes", "tools/spv", "sim")]
import gpuasm
from cubes import png
W, H = 640, 480
SIZE = 16384                             # what the demos' serial loader brings (END_PAGE 0x7F4; cubes.py's brings 8192)
MOST = 57344                             # a program's most: what is behind the first SIZE bytes, crt.S reads (the stack comes down from 0x7FFF00)
ENV16 = dict(os.environ, RVP="1", MAXB=str(MOST))
RASTER = ("knot_ps.s", "knot_ps", "knot_ps.h")
PROGRAM = {"toon": ("toon_ps.s", "toon_ps", "toon_ps.h"), "model": RASTER, "dragon": RASTER, "knot": RASTER, "ridge": RASTER, "terrain": RASTER, "waves": RASTER, "julia": ("fractal.s", "julia_s", "julia_h.h"), "mandel": ("fractal.s", "mandel_s", "mandel_h.h")}
SHADERS = {"toon": ("toon_ps", "toon_vs", "toon_setup"), "model": ("model_vs", "model_setup"), "dragon": ("dragon_vs", "model_setup"), "knot": ("knot_vs", "knot_setup"), "ridge": ("knot_vs", "knot_setup"), "terrain": ("terrain_vs", "terrain_setup"), "waves": ("waves_vs",)}    # in the order of the demo's programs[]
PMD = os.environ.get("PMD")               # model: the .pmd file; dragon: PLY (mesh.py)
FROM = {"toon": PMD, "model": PMD, "dragon": os.environ.get("PLY")}
LOADED = tuple(FROM)                      # the demos that take their model over the serial line
MARK = {"toon": b"toon", "model": b"modl", "dragon": b"drgn", "knot": b"knot", "ridge": b"ridg", "terrain": b"terr", "waves": b"wave", "julia": b"juli", "mandel": b"mand"}


LIGHT = ("toon_light_ps", "toon_light_vs", "toon_light_setup")


def shadow(name, out):
    """was toon built with SHADOW=1?"""
    return name == "toon" and "LNQUAD" in open(f"{out}/toon_data.h").read()


def program(name):
    """the demo's CPU program: NAME.cpp or NAME.c"""
    return next(f for f in (f"{HERE}/{name}.cpp", f"{HERE}/{name}.c") if os.path.exists(f))


def source(p, out):
    if p in ("toon_vs", "toon_light_vs") and "#define NBONE" in open(f"{out}/toon_data.h").read(): return p + "_dance"
    if p in ("toon_setup", "toon_light_setup") and "#define SREC" in (h := open(f"{out}/toon_data.h").read()): return p + "_srec" + "2" * ("#define SREC 2" in h)
    return "toon_vs_shadow" if p == "toon_vs" and shadow("toon", out) else p


def fractal(name):
    """fractal.s with its loops written out"""
    turn = lambda x, y, x2, y2: f"FMUL F8, {x}, {x}|FMUL F9, {y}, {y}|{{}}FMUL F10, {x}, {y}|FMAC {y2}, F10, #19|FSUB F11, F8, F9|FADD {x2}, F11, F5|"      # z^2 + c
    # the points of the big heart and of the round bulb left of it never leave: q (q + x - 1/4) <= y^2 / 4 with q = (x - 1/4)^2 + y^2, and (x + 1)^2 + y^2 <= 1/16
    inside = ("MOV R9, #4|FCVTU F8, R9|FRCP F8, F8|FSUB F9, F3, F8|FMUL F10, F4, F4|FMUL F11, F9, F9|FADD F11, F11, F10|FADD F12, F11, F9|FMUL F12, F12, F11|FMUL F13, F10, F8|CMPF.le R10, F12, F13|"
              "MOV R8, #1|FCVTU F1, R8|FADD F9, F3, F1|FMUL F9, F9, F9|FADD F9, F9, F10|FMUL F11, F8, F8|CMPF.le R14, F9, F11|OR R10, R10, R14|OR R12, R12, R10|MOV R8, #@TURNS|CMOV R13, R10, R8|")
    exact = turn("F3", "F4", "F3", "F4").format("FADD F12, F8, F9|CMPF.le R9, F12, F7|AND R14, R14, R9|ADD R13, R13, R14|") * 4

    def fast(x, y, k, x2, y2, k2):
        l = [(x, y), ("F16", "F17"), ("F18", "F19"), ("F20", "F21"), (x2, y2)]
        return "".join(turn(*a, *b).format("") for a, b in zip(l, l[1:])) + f"FMUL F8, {x2}, {x2}|FMUL F9, {y2}, {y2}|FADD F12, F8, F9|CMPF.le R9, F12, F7|OR R9, R9, R12|ADD {k2}, {k}, #4|MUL R9, R9, {k2}|VOTE R9|"
    res = []
    for l in open(f"{HERE}/fractal.s"):
        l = l.split(";")[0].rstrip(); w = l.split()
        if l[:1] == "@":
            l = "|" + {"@INSIDE": inside if name == "mandel" else "", "@EXACT": exact, "@FAST": fast(*w[1:]) if len(w) > 1 else ""}[w[0]]
        res += [("    " if l[0] == "|" else "") + x for x in l.split("|") if x.strip()] if l else []
    return "\n".join(res).replace("@TURNS", "128" if name == "mandel" else "64") + "\n"


def headers(name, out):
    src, array, header = PROGRAM[name]
    if src == "fractal.s":
        open(f"{out}/{name}.s", "w").write(fractal(name)); open(f"{out}/{header}", "w").write(gpuasm.header(f"{out}/{name}.s", array, True)); return
    open(f"{out}/{header}", "w").write(gpuasm.header(f"{HERE}/{src}", array))
    if name in SHADERS:                                  # its compute shaders
        open(f"{out}/{ {'ridge': 'knot', 'dragon': 'model'}.get(name, name)}_gpu.h", "w").write("".join(gpuasm.header(f"{HERE}/{source(p, out)}.s", p) for p in SHADERS[name] + LIGHT * shadow(name, out)))


def build(name, out, *flags):
    os.makedirs(out, exist_ok=True)
    if FROM.get(name):
        import mesh, toonmesh
        (toonmesh if name == "toon" else mesh).build(os.path.abspath(FROM[name]), out)
    headers(name, out)
    subprocess.run([f"{HERE}/../mk.sh", program(name), f"{out}/{name}.hex", "-I", out, *flags, *(["-DNOWAIT"] if os.environ.get("NOWAIT") == "1" else [])], env=ENV16, check=True)
    b = open(f"{out}/{name}.hex.bin", "rb").read(); size = len(b); assert size <= MOST, f"{size} bytes: {MOST} at the most"
    b += bytes(max(0, SIZE - size)); b = b"".join(b[i: i + 4][::-1] for i in range(0, len(b), 4))     # (words, highest byte first; behind SIZE: crt.S takes them)
    open(f"{out}/{name}.bin", "wb").write(bytes(64) + struct.pack(">I", 0x253) + b)
    serial(out)
    print(f"program: {size} bytes" + (f", {size - SIZE} of them behind the first {SIZE}" if size > SIZE else f" of {SIZE}"))


def serial(out):
    """the loader for the serial line that takes SIZE bytes"""
    subprocess.run([f"{HERE}/../mk.sh", f"{HERE}/../bootser.S", f"{out}/bootserw.hex", "-DEND_PAGE=0x7F4"], env=dict(os.environ, RVP="1"), check=True)


HOSTFLAGS = []                                       # (reel.py)


def host(name, out, *args, built=set()):
    if name not in built:
        built.add(name); src = program(name); subprocess.run([*(["c++", "-std=gnu++20"] if src.endswith("cpp") else ["cc"]), "-O2", "-DHOST", *HOSTFLAGS, "-I", out, "-o", f"{out}/{name}_host", src], check=True)
    return subprocess.run([f"{out}/{name}_host", *map(str, args)], capture_output=True, text=True, check=True).stdout.split()


def text(src, end=""):
    return "".join(l.split(";")[0].rstrip() + "\n" for l in open(f"{HERE}/{src}") if l.split(";")[0].strip()) + end


def records(name, out, frame):
    """what the board has in the SDRAM after the compute shaders: the C code's data and records, then the launches in sim32.py -> the records (32 words a pair), the texture, the background"""
    import sim32
    d = np.array([int(x, 16) for x in host(name, out, frame)], np.uint32)
    npair, nl = int(d[0]), int(d[1]); heads = d[2: 2 + 18 * nl].reshape(nl, 18); w = d[2 + 18 * nl:]
    far, tex, clear = w[: 0x34000].copy(), w[0x34000: -1], int(w[-1])                        # far: from word 0x140000
    codes = [sim32.parse(text(p + ".s")) for p in SHADERS[name]]
    for prog, threads, *const in heads:
        m = sim32.Machine(codes[prog], np.zeros(32768, np.uint32), fp18=True, k138=dict(local=None, shared=0, slots=[("num", v) for v in const])); m.far = far
        m.run(int(threads), {}, warp=int(threads))
    on = far[0x32000: 0x32000 + npair] != 0x80007FFF
    return far[0x10000: 0x10000 + npair * 32].reshape(npair, 32)[on].ravel(), tex, clear


def model_records(name, out, frame):
    """model.cpp: the constants from the C code, the data from model.blob (as the program receives it), the two shaders in sim32.py"""
    import sim32
    d = np.array([int(x, 16) for x in host(name, out, frame)[: 2000]], np.uint32)
    nl = int(d[1]); heads = d[2: 2 + 18 * nl].reshape(nl, 18); npair = int(d[0])
    sizes = dict((l.split()[1], int(l.split()[2])) for l in open(f"{out}/model_data.h"))
    pad = lambda n: n + 7 & ~7
    blob = np.frombuffer(open(f"{out}/model.blob", "rb").read(), ">u4").astype(np.uint32)
    nv, nq = pad(sizes["NVERT"] * 4), pad(sizes["NQUAD"] * 2)
    sim32.FAR = 0x200000 + 0xA0000                          # this demo's data is from word 0x0A0000 on (model.cpp)
    far = np.zeros(0x150000, np.uint32)
    far[: nv] = blob[: nv]; far[0x20000: 0x20000 + nq] = blob[nv: nv + nq]; far[0x64000: 0x6B000] = 0x80007FFF
    codes = [sim32.parse(text(p + ".s")) for p in SHADERS[name]]
    for prog, threads, *const in heads:
        m = sim32.Machine(codes[prog], np.zeros(32768, np.uint32), fp18=True, k138=dict(local=None, shared=0, slots=[("num", v) for v in const])); m.far = far
        m.run(int(threads), {}, warp=int(threads))
    on = far[0x64000: 0x64000 + npair] != 0x80007FFF
    sim32.FAR = 0x340000
    return far[0x70000: 0x70000 + npair * 32].reshape(npair, 32)[on].ravel(), blob[nv + nq:], 0x2126


def model_raster(name, out, frame):
    import run_spv as R
    from run_spv import S
    S.W, S.H = W, H; R.W, R.H = W, H
    rec, tw, clear = model_records(name, out, frame) if name in LOADED else records(name, out, frame); n = len(rec) // 32
    across = 32 if name in LOADED else 16                  # the texture: tiles of 8 x 8 (a word two texels), this many in a row
    atlas = np.zeros((len(tw) // 32 // across * 8, across * 8), np.uint32)
    for i, x in enumerate(tw):
        t, k = i >> 5, i & 31; y, c = t // across * 8 + (k >> 2), t % across * 8 + (k & 3) * 2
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
    _, cb, tie, _, quads, _ = R.paint(Sh, draws, np.zeros(1024, np.uint32), np.zeros(1, np.uint32), np.tile(atlas, (256 // atlas.shape[0], 256 // atlas.shape[1])))
    print(f"frame {frame}: {n} pairs, {len(draws)} triangles, {quads} quads, {(cb != clear).sum()} pixels drawn, {tie.sum()} where two are equally deep")
    return cb.astype(np.uint16), tie


def model_julia(name, out, frame):
    import sim32
    fb = 0x400000 | 2 * 0x140000; pal = fb + 2 * 512 * 480           # sim32's Machine.far: what bit 22 reaches
    code = sim32.parse(fractal(name)); d = np.array([int(x, 16) for x in host(name, out, frame, fb, pal)], np.uint32); n = d[0]; far = np.zeros(512 * 480 + len(d) - 1 - 16 * n, np.uint32)
    far[512 * 480:] = d[1 + 16 * n:]
    for c in d[1: 1 + 16 * n].reshape(n, 16):
        m = sim32.Machine(code, np.zeros(32768, np.uint32), fp18=True, k138=dict(local=None, shared=0, slots=[("num", v) for v in c])); m.far = far        # (C[16 ..] are the launch's constants)
        m.run(320, {}, warp=320)
    img = far[: 512 * 480].reshape(480, 512)[:, :320].copy().view("<u2").reshape(480, 640)
    print(f"frame {frame}: {len(np.unique(img))} colours")
    return img, np.zeros(img.shape, bool)


def model(name, out, frame):
    import toonmodel
    cb, tie = toonmodel.model(out, frame, text) if name == "toon" else model_julia(name, out, frame) if name in ("julia", "mandel") else model_raster(name, out, frame)
    png(cb, f"{out}/model.png")
    return cb, tie


def prof(name, out, frames=8):
    import collections, glob
    build(name, out, "-DPRELOADED")                              # (the emulator has the whole program in its memory)
    subprocess.run(["cc", "-O2", "-o", f"{out}/rvprof", f"{HERE}/../rvprof.c"], check=True)
    subprocess.run([f"{out}/rvprof", f"{out}/{name}.hex.bin", str(frames), f"{out}/prof.txt"], check=True)
    rows = [l.split() for l in open(f"{out}/prof.txt")]
    a2l = sorted(glob.glob(os.path.expanduser("~/.espressif/tools/riscv32-esp-elf/*/riscv32-esp-elf/bin/riscv32-esp-elf-addr2line")))[-1]
    names = subprocess.run([a2l, "-C", "-f", "-i", "-a", "-e", f"{out}/{name}.hex.elf"], input="".join(r[0] + "\n" for r in rows), capture_output=True, text=True, check=True).stdout.splitlines()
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


def board(name, out, port, wait=3.0, started=False):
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
    if not started:
        send(open(f"{out}/{name}.bin", "rb").read())
    if name in LOADED and not started:                                                # the program has started and waits for the model
        if not pump(10, lambda: b"load\r\n" in buf):
            sys.exit(f"the program did not start; the board said {bytes(buf[:80])!r}")
        t = time.time(); send(struct.pack(">I", 0x253) + open(f"{out}/model.blob", "rb").read()); print(f"model sent in {time.time() - t:.0f} s")
    if not started and not pump(10, lambda: mark in buf):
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
    buf.clear()
    for _ in range(5):                                                # the program looks at the line once a frame and may meet a stop bit (dragon, 4 frames/s: 7% of the times): ask again
        send(bytes(20000 if name == "mandel" else 4000))              # (0.35 s of start bits)
        if pump(3, lambda: b"PIC " in buf):
            break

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
    elif cmd == "prof":
        prof(name, out, *map(int, sys.argv[4:5]))
    elif cmd == "board":
        sys.exit(board(name, out, sys.argv[4]))
    elif cmd == "watch":
        sys.exit(board(name, out, sys.argv[4], started=True))
