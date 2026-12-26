#!/usr/bin/env python3
"""The cubes demo (cubes.c): build, model, board.
  cubes.py build OUT            cubes_ps.s -> OUT/cubes_ps.h (tools/spv/k138.py's words with sbann.py's waits); OUT/cubes.bin, what bootser.S takes over the serial line
  cubes.py model OUT FRAME      the picture of that frame: cubes.c compiled for the computer makes its records, sim32.py runs the shader -> OUT/model.png, model.npy
  cubes.py picture OUT PORT [PNG]   only the picture, from a board where it runs already
  cubes.py board OUT PORT [PNG] send OUT/cubes.bin to a board whose circuit has the serial loader, ask for the picture on the screen, compare it with the model's, pixel by pixel"""
import os, select, struct, subprocess, sys, termios, time
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, "../../../.."))
sys.path[:0] = [os.path.join(ROOT, p) for p in ("syn/host", "syn/host/mcu", "tools/spv", "sim")]
import gpuasm
W, H = 640, 480
CLEAR = 0x1127


def words_of():
    return gpuasm.words(f"{HERE}/cubes_ps.s")


def build(out):
    os.makedirs(out, exist_ok=True)
    assert len(words_of()) <= 4                              # (cubes.c writes one burst of them)
    open(f"{out}/cubes_ps.h", "w").write(gpuasm.header(f"{HERE}/cubes_ps.s", "cubes_ps"))
    subprocess.run([f"{HERE}/../mk.sh", f"{HERE}/cubes.c", f"{out}/cubes.hex", "-I", out], env=dict(os.environ, RVP="1"), check=True)
    b = open(f"{out}/cubes.hex.bin", "rb").read(); size = len(b); assert size <= 8192, f"{size} bytes: the serial loader brings 8192"
    b += bytes(8192 - len(b)); b = b"".join(b[i: i + 4][::-1] for i in range(0, 8192, 4))     # (the loader takes words, highest byte first)
    open(f"{out}/cubes.bin", "wb").write(bytes(64) + struct.pack(">I", 0x253) + b)
    subprocess.run([f"{HERE}/../mk.sh", f"{HERE}/../bootser.S", f"{out}/bootserw.hex", "-DEND_PAGE=0x7F2"], env=dict(os.environ, RVP="1"), check=True)
    dis = subprocess.run(f"$HOME/.espressif/tools/riscv32-esp-elf/*/riscv32-esp-elf/bin/riscv32-esp-elf-objdump -d {out}/cubes.hex.elf", shell=True, capture_output=True, text=True).stdout
    assert "\tsb\t" not in dis and "\tsh\t" not in dis, "sb or sh: they spoil other bytes on circuits from before the fix of issue 19"
    print(f"program: {size} of 8192 bytes")


def model(out, frame):
    import numpy as np
    import run_spv as R
    from run_spv import S, sim32
    S.W, S.H = W, H; R.W, R.H = W, H
    subprocess.run(["cc", "-O2", "-DHOST", "-I", out, "-o", f"{out}/cubes_host", f"{HERE}/cubes.c"], check=True)
    d = subprocess.run([f"{out}/cubes_host", str(frame)], capture_output=True, text=True, check=True).stdout.split()
    n = int(d[0]); rec = [int(x, 16) for x in d[1:]]
    s16 = lambda v: (v + 0x8000 & 0xFFFF) - 0x8000
    draws = []
    for j in range(n):
        r = rec[32 * j: 32 * j + 32]; v = [(s16(r[13 + i] & 0xFFFF), s16(r[13 + i] >> 16)) for i in range(4)]
        for t, c in enumerate(((0, 1, 2), (0, 2, 3))):
            if t and v[3] == v[0]:
                continue
            p = [v[i] for i in c]; b = S.draw_box([x for x, _ in p], [y for _, y in p], r[12] >> (31 - t) & 1)
            if b:
                tri = np.zeros(28, np.uint32); tri[:4] = r[:4] if t == 0 else r[17:21]
                draws.append(dict(b, org=p[0], tri=tri))

    class Sh:                                               # what paint() needs of a compiled shader
        text = "".join(l.split(";")[0].rstrip() + "\n" for l in open(f"{HERE}/cubes_ps.s") if l.split(";")[0].strip()) + "EXIT\n"
        info = dict(frame=0, slots=[], shared=0, local=None)
    R.RR.rgb565 = lambda *a: CLEAR
    zb, cb, tie, _, quads, _ = R.paint(Sh, draws, np.zeros(1024, np.uint32), np.zeros(1, np.uint32))
    np.save(f"{out}/model.npy", cb.astype(np.uint16)); np.save(f"{out}/tie.npy", tie)
    png(cb, f"{out}/model.png")
    print(f"frame {frame}: {n} pairs, {len(draws)} triangles, {quads} quads, {(cb != CLEAR).sum()} pixels drawn, {tie.sum()} where two are equally deep")
    return n, cb.astype(np.uint16), tie


def png(a, name):
    import numpy as np
    try:
        from PIL import Image
    except ImportError:
        return
    a = np.asarray(a, np.uint32)
    Image.fromarray(np.stack([(a >> 11) * 255 // 31, (a >> 5 & 63) * 255 // 63, (a & 31) * 255 // 31], -1).astype(np.uint8)).save(name)


def board(out, port, shot=None, wait=3.0):
    import numpy as np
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
    if wait is not None:
        send(open(f"{out}/cubes.bin", "rb").read())
        if not pump(5, lambda: b"cube\r\n" in buf):
            sys.exit(f"the program did not start; the board said {bytes(buf[:80])!r}")
        print("the program runs")
        pump(wait)
        for l in bytes(buf).split(b"\r\n"):
            if l.startswith(b"f "):
                print("  " + l.decode())
    buf.clear(); send(bytes(600))           # (the program looks at the line once a frame: 50 ms of start bits)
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
    png(got, shot or f"{out}/board.png"); np.save(f"{out}/board.npy", got)
    mn, cb, tie = model(out, frame); bad = (got != cb) & ~tie
    print(f"board: frame {frame}, {n} pairs (model {mn}); {bad.sum()} of {got.size} pixels differ from the model, ties left out ({((got != cb) & tie).sum()})")
    for y, x in np.argwhere(bad)[:6]:
        print(f"  {x}, {y}: board {got[y, x]:04x}, model {cb[y, x]:04x}")
    return int(bad.any() or n != mn)


if __name__ == "__main__":
    cmd, out = sys.argv[1], os.path.abspath(sys.argv[2])
    if cmd == "build":
        build(out)
    elif cmd == "model":
        model(out, int(sys.argv[3]))
    elif cmd in ("board", "picture"):
        sys.exit(board(out, sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None, None if cmd == "picture" else 3.0))
