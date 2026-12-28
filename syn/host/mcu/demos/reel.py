#!/usr/bin/env python3
"""The demos one after the other without a pause: everything is in the SDRAM from the start, what a demo works out before its first frame was worked out here, and between two demos reel.cpp only
moves what lies in the next one's way.
  reel.py build OUT [DEMO ...]          default: all whose models are named: MODEL=x.pmd|x.obj (model), PLY=x.ply (dragon), PMD= VMD= SHADOW=1 SREC=2 (toon)
  reel.py board OUT PORT                sends it (about 3 minutes, once)
  reel.py take PORT                     starts the board from its flash, where the reel is, and has it wait for a program on the serial line instead (then demo.py board, reel.py board as ever)
  reel.py time OUT PORT [SECONDS]       from the last frame of a demo to the first of the next
  reel.py look OUT PORT [DEMO ...]      a picture of each of these demos (default: all), against the PC's model"""
import collections, os, re, struct, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import numpy as np
END = {"knot": 299, "ridge": 149, "terrain": 299, "waves": 299, "julia": 47, "mandel": 69, "model": 299, "dragon": 41, "toon": 599}      # a demo's last frame, an odd number
ORDER = ["knot", "terrain", "julia", "waves", "model", "mandel", "ridge", "toon", "dragon"]
F, TOP, CELL = 0x3C000, 0x1FC000, 64                          # words of a frame; behind TOP: the CPU's program and reel.cpp; the unit of the moves
DIRECTOR = 0x1FE000
up = lambda n, k=CELL: -(-n // k) * k


def env(name):
    e = dict(os.environ)
    if name == "model": e["PMD"] = e.get("MODEL", "")
    if name != "toon":
        for k in ("VMD", "SHADOW", "SREC"): e.pop(k, None)
    return e


def one(name, out):
    """(in a process of its own) builds the demo; the SDRAM before its first frame -> OUT/init.bin"""
    import demo
    flag = f"-DREEL={END[name]}"; demo.HOSTFLAGS.append(flag); demo.build(name, out, flag)
    if name in ("julia", "mandel"): demo.host(name, out, 0, 0, 0, f"{out}/init.bin")
    elif name == "toon": demo.host(name, out, 0, f"{out}/model.blob", f"{out}/init.bin")
    else: demo.host(name, out, 0, f"{out}/init.bin")
    if name in ("model", "dragon"):
        m = np.fromfile(f"{out}/init.bin", "<u4"); b = np.fromfile(f"{out}/model.blob", ">u4"); d = defines(f"{out}/model_data.h"); i = 0
        for at, n in ((0xA0000, up(d["NVERT"] * 4, 8)), (0xC0000, up(d["NQUAD"] * 2, 8)), (0x90000, 32768)): m[at: at + n] = b[i: i + n]; i += n
        assert i == len(b); m.tofile(f"{out}/init.bin")


def defines(p): return {k: int(v, 0) for k, v in re.findall(r"#define (\w+) (\w+)\s", open(p).read()) if re.fullmatch(r"0x[0-9a-fA-F]+|\d+", v)}


def frame(at):
    """a picture's words: of the 512 of a row, 320 are drawn and shown. The other 192 are free: 92160 words a picture"""
    return [(at + 512 * y, 320) for y in range(480)]


def layout(name, out):
    """(what it only reads, what it writes): lists of (address, words). The addresses are the demos' (docs/demos.md)"""
    if name in ("julia", "mandel"): return [(0x100000, 1024), (0x102800, 136)], [*frame(0), *frame(0x1A0000), (0x104000, 960 * 24)]
    if name == "toon":
        d = defines(f"{out}/toon_data.h"); lq, lv, ln = (d.get(k, 0) for k in ("LNQUAD", "LNVERT", "LNLAUNCH"))
        return ([(0x80000, 0x8000), (0x90000, 0x2000), (0x92000, 24 * d["NLAUNCH"]), (0x93000, 24 * ln), (0x94008, 8 * d["NVERT"]), (0xBC008, 8 * d["NQUAD"]), (0x188008, 8 * lv), (0x1A0008, 8 * lq),
                 (0xD8000, up(4 * d["NBONE"] * d["NPOSE"], 8))],
                [*frame(0), *frame(0x40000), (0x88000, up(d["NREC"])), (0xF8000, 32 * d["NREC"]), (0x178000, 0x8000), (0x1D0000, up(lq)), (0x1D4000, 16 * d["NBONE"])])
    if name in ("model", "dragon"):
        d = defines(f"{out}/model_data.h"); v, q = d["NVERT"], d["NQUAD"]
        return ([(0x90000, 0x8000), (0x100000, 0x1800), (0xA0000, 4 * v), (0xC0000, 2 * q)],
                [*frame(0), *frame(0x40000), (0x101800, 0x800), (0xD0000, 8 * v), (0x104000, up(q)), (0x110000, 32 * q)])
    mesh = {"knot": 64 * 8 * 8, "ridge": 256 * 16 * 8}.get(name, 0)
    return [(0x90000, 0x1000), (0x100000, 0x1800), *([(0x140000, mesh)] if mesh else [])], [*frame(0), *frame(0x1A0000), (0x101800, 0x800), (0x140000 + mesh, 0x34000 - mesh)]


cells = lambda spans: {c for a, n in spans if n for c in range(a // CELL, (a + n - 1) // CELL + 1)}


def plan(order, spans, progs):
    """where everything lies, and the moves before each demo. A piece is (demo, k): the k-th cell of the memory as the demo wants it, or ("prog", demo, k), a cell of its program, which may lie anywhere.
    -> what to load {cell: piece}, steps [moves, where the program lies], the step that follows the last"""
    home = {d: {(d, c): c for c in cells(spans[d][0])} for d in order}; writes = {d: cells(spans[d][1]) for d in order}
    for d in order: assert not set(home[d].values()) & writes[d], (d, "reads and writes the same cells", [hex(c * CELL) for c in sorted(set(home[d].values()) & writes[d])][:4])
    size = {d: up(len(progs[d])) // CELL for d in order}; every = [p for d in order for p in home[d]] + [("prog", d, 0) for d in order]
    in_use = {d: writes[d] | set(home[d].values()) for d in order}; top = TOP // CELL; N = len(order)
    width = lambda p: size[p[1]] if p[0] == "prog" else 1
    safe = np.zeros((N, top), bool)                                     # may something else lie here while demo i runs?
    for i, d in enumerate(order): safe[i] = True; safe[i, list(in_use[d])] = False
    where = collections.defaultdict(set)

    def place(items, i, kept, full):
        """cells for pieces that lie nowhere safe while demo i runs: those that stay safe longest, first those where nothing lies (kept: never; full: a copy that is not needed)"""
        life = np.zeros(top, int); go = np.ones(top, bool)
        for k in range(N): go &= safe[(i + k) % N]; life += go
        life = 2 * life - np.isin(np.arange(top), list(full)); life[~safe[i]] = 0; life[list(kept)] = 0; res = []; left = []
        for p in sorted(items, key=lambda p: -width(p)):                # where it lay a lap ago, so that the laps become the same
            c = liked.get((p, i))
            if c is not None and life[c: c + width(p)].min() > 0: life[c: c + width(p)] = 0; res.append((p, c))
            else: left.append(p)
        for p in left:
            w = width(p); low = np.lib.stride_tricks.sliding_window_view(life, w).min(1) if w > 1 else life
            best = int(low.argmax()); assert low[best] > 0, "no room"
            life[best: best + w] = 0; res.append((p, best))
        liked.update({(p, i): c for p, c in res}); return res

    def order_moves(todo, d):
        """todo: [from, to, cells]: so that nothing is written over before it was read; a ring is opened through a free place in what the demo writes itself"""
        done = []; todo = [list(m) for m in todo]
        src = collections.Counter(x for a, _, n in todo for x in range(a, a + n)); dst = {x for _, b, n in todo for x in range(b, b + n)}
        spare = [x for x in sorted(writes[d]) if x * CELL >= F and x not in src and x not in dst]
        while todo:
            rest = []
            for m in todo:
                a, b, n = m; own = collections.Counter(range(a, a + n))
                if any(src[x] - own[x] > 0 for x in range(b, b + n)): rest.append(m); continue
                done.append((a, b, n)); src.subtract(own)
            if len(rest) == len(todo):
                m = next(m for m in rest if m[2] == 1); x = spare.pop(); done.append((m[0], x, 1)); src[m[0]] -= 1; src[x] += 1; m[0] = x
            todo = rest
        return done
    def one_step(i, to=None):
        d = order[i]
        own = home[d]; ok = lambda p, c: safe[i, c: c + width(p)].all()
        kept = {}                                                   # the others: where one stays
        for p in every:
            if p not in own:
                good = [c for c in where[p] if ok(p, c)]
                if good: kept[p] = liked[p, i] if liked.get((p, i)) in good else min(good); liked[p, i] = kept[p]
        keep = {x for p, c in kept.items() for x in range(c, c + width(p))}; full = {x for p in every for c in where[p] for x in range(c, c + width(p))}
        new = dict(place([p for p in every if p not in own and p not in kept], i, keep, full)) if to is None else {p: c for p, c in to.items() if p not in own}
        todo = [(min(where[p]), c, width(p)) for p, c in new.items() if c not in where[p]] + [(min(where[p]), c, 1) for p, c in own.items() if c not in where[p]]
        moves = order_moves(sorted(todo, key=lambda m: m[1]), d)
        written = {x for _, b, n in moves for x in range(b, b + n)} | writes[d]
        for p in every:
            at = own.get(p, new.get(p))
            where[p] = {c for c in where[p] if c == at or not written & set(range(c, c + width(p)))} | ({at} if at is not None else set())
        return moves, min(where[("prog", d, 0)])

    # everything placed as if the first demo came next; a few laps, until the pieces have found their places; then the lap that is kept: from what lies there while the first demo
    # runs (that is loaded) to the same again
    liked = {}
    for p, c in home[order[0]].items(): where[p].add(c)
    for p, c in place([p for p in every if p not in home[order[0]]], 0, (), ()): where[p].add(c)
    for i in [*range(N)] * 3 + [0]: one_step(i)
    first = {p: home[order[0]].get(p, liked.get((p, 0), 0)) for p in every}
    for p in every: first[p] = first[p] if first[p] in where[p] else min(where[p]); where[p] = {first[p]}
    steps = [([], first["prog", order[0], 0])] + [one_step(i) for i in range(1, N)] + [one_step(0, first)]
    assert all(first[p] in where[p] for p in every)
    return {c: p for p, c in first.items()}, steps, 1


def runs(moves):
    """neighbouring moves in one"""
    out = []
    for a, b, n in moves:
        if out and out[-1][0] + out[-1][2] == a and out[-1][1] + out[-1][2] == b: out[-1][2] += n
        else: out.append([a, b, n])
    return out


def check(order, spans, init, steps, again, data, progs):
    """the moves carried out on an array: does every demo find what it wants, its program included?"""
    rng = np.random.default_rng(1); mem = rng.integers(0, 1 << 32, TOP, np.uint32); shown = cells(frame(0))
    for at, w in init: mem[at: at + len(w)] = w
    for s in list(range(len(steps))) * 1 + list(range(again, len(steps))) * 2:
        d = order[s % len(order)]; moves, prog = steps[s]
        for a, b, n in runs(moves):
            a, b, n = a * CELL, b * CELL, n * CELL; assert not set(range(a0 := b // CELL, a0 + n // CELL)) & shown, "the picture on the screen"
            for k in range(0, n, 8): mem[b + k: b + k + 8] = mem[a + k: a + k + 8]
        assert (mem[prog * CELL: prog * CELL + len(progs[d])] == progs[d]).all(), (s, d, "program")
        for c in cells(spans[d][0]): assert (mem[c * CELL: c * CELL + CELL] == data[d][c * CELL: c * CELL + CELL]).all(), (s, d, hex(c * CELL))
        for c in cells(spans[d][1]): mem[c * CELL: c * CELL + CELL] = rng.integers(0, 1 << 32, CELL, np.uint32)
    return True


def build(out, names):
    os.makedirs(out, exist_ok=True); have = {"model": "MODEL", "dragon": "PLY", "toon": "VMD"}
    order = names or [d for d in ORDER if os.environ.get(have.get(d, "HOME"))]
    jobs = [] if os.environ.get("PLAN") else [(d, subprocess.Popen([sys.executable, __file__, "one", d, f"{out}/{d}"], env=env(d), stdout=open(f"{out}/{d}.log", "w"), stderr=subprocess.STDOUT)) for d in order]
    for d, p in jobs: assert p.wait() == 0, open(f"{out}/{d}.log").read()[-1500:]
    data = {d: np.fromfile(f"{out}/{d}/init.bin", "<u4") for d in order}; spans = {d: layout(d, f"{out}/{d}") for d in order}
    progs = {d: np.frombuffer((b := open(f"{out}/{d}/{d}.hex.bin", "rb").read()) + bytes(-len(b) % (4 * CELL)), "<u4") for d in order}
    for d in order:                                                   # nothing the demo prepares may be missing from the layout
        z = data[d].copy(); [z.__setitem__(slice(a, a + n), 0) for part in spans[d] for a, n in part]
        for a, n in spans[d][1]:
            if n == 320: z[a: a + 512] = 0                              # (toon's background() fills the whole rows)
        left = np.flatnonzero(z); assert not len(left), (d, "not in layout()", [hex(x) for x in left[:4]])
    cellinit, steps, again = plan(order, spans, progs); init = []
    for c, p in sorted(cellinit.items()):
        w = progs[p[1]] if p[0] == "prog" else data[p[0]][p[1] * CELL: p[1] * CELL + CELL]
        if init and init[-1][0] + sum(map(len, init[-1][1])) == c * CELL: init[-1][1].append(w)
        else: init.append((c * CELL, [w]))
    init = [(a, np.concatenate(w)) for a, w in init]; check(order, spans, init, steps, again, data, progs)
    table = []; lines = []
    for s, (moves, prog) in enumerate(steps):
        r = runs(moves); d = order[s % len(order)]; lines.append((len(table), len(r), prog * CELL, len(progs[d]) // 8)); table += r
        print(f"  before {d:8} {sum(n for *_, n in r) * CELL:7} words in {len(r):3} moves, program {len(progs[d])}")
    with open(f"{out}/reel_table.h", "w") as f:
        f.write(f"#define NSTEP {len(steps)}\n#define AGAIN {again}\nstatic const u32 MOVES[] = {{{', '.join(hex(a | b << 16) for a, b, _ in table)}}};\nstatic const unsigned short CELLS[] = {{{', '.join(str(n) for *_, n in table)}}};\nstatic const u32 STEPS[][4] = {{{', '.join('{%d, %d, 0x%x, %d}' % l for l in lines)}}};\n")
    ld = open(f"{HERE}/../rvp.ld").read().replace("0x7F0000", "0x7F8000"); open(f"{out}/reel.ld", "w").write(ld)
    g = sorted(__import__("glob").glob(os.path.expanduser("~/.espressif/tools/riscv32-esp-elf/*/riscv32-esp-elf/bin/riscv32-esp-elf-g++")))[-1]
    flags = ["-std=gnu++20", "-march=rv32i_zmmul", "-mabi=ilp32", "-O2", "-ffreestanding", "-nostdlib", "-nostartfiles", "-fno-builtin", "-fno-tree-loop-distribute-patterns", "-fno-exceptions", "-fno-rtti", "-DRVP", "-I", out]
    subprocess.run([g, *flags, "-T", f"{out}/reel.ld", f"{HERE}/../crt.S", f"{HERE}/reel.cpp", "-Wl,--build-id=none", "-Wl,--no-warn-rwx-segments", "-o", f"{out}/reel.elf"], check=True)
    subprocess.run([g[:-3] + "objcopy", "-O", "binary", f"{out}/reel.elf", f"{out}/reel.bin"], check=True); b = open(f"{out}/reel.bin", "rb").read(); assert len(b) <= 0x6000, "reel.cpp is too long"
    init.append((DIRECTOR, np.frombuffer(b + bytes(-len(b) % 32), "<u4")))
    a = b2 = 0; blob = b""
    allw = np.concatenate([w for _, w in init]).astype(np.uint64); a = np.cumsum(allw) & 0xFFFFFFFF; b2 = int(a.sum() & 0xFFFFFFFF)
    for at, w in init: assert len(w) % 8 == 0; blob += struct.pack(">2I", len(w) // 8, at) + w.astype(">u4").tobytes()
    open(f"{out}/reel.blob", "wb").write(blob + struct.pack(">2I", 0, b2)); open(f"{out}/order.txt", "w").write(" ".join(order))
    import demo
    demo.serial(out); w = open(f"{out}/bootserw.hex").read().split()[480:]; open(f"{out}/serial_words.h", "w").write(f"static const u32 SERIAL[32] = {{{', '.join('0x' + x for x in w)}}};\n")
    for kind, flag in (("load", []), ("flash", ["-DFLASH"])):
        subprocess.run([f"{HERE}/../mk.sh", f"{HERE}/reelload.cpp", f"{out}/{kind}.hex", "-I", out, *flag], env=demo.ENV16, check=True)
        p = open(f"{out}/{kind}.hex.bin", "rb").read(); p += bytes(demo.SIZE - len(p)); p = b"".join(p[i: i + 4][::-1] for i in range(0, len(p), 4))
        if flag: open(f"{out}/flash.bin", "wb").write(b"RV20" + struct.pack(">I", len(p) // 4) + p + open(f"{out}/reel.blob", "rb").read())          # flash_image.py's DATA
        else: open(f"{out}/load.bin", "wb").write(bytes(64) + struct.pack(">I", 0x253) + p)
    print(f"{len(order)} demos, {len(allw)} words to load: {len(blob) * 10 / 115200:.0f} s; reel.cpp {len(b)} bytes, {len(steps)} steps, then from {again} on")


class Port:
    def __init__(s, p):
        import termios
        s.f = os.open(p, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK); a = termios.tcgetattr(s.f); a[0] = a[1] = a[3] = 0; a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL; a[4] = a[5] = termios.B115200
        termios.tcsetattr(s.f, termios.TCSANOW, a); termios.tcflush(s.f, termios.TCIOFLUSH); s.buf = bytearray()

    def pump(s, t, stop=lambda: False):
        import select
        end = time.time() + t
        while time.time() < end and not stop():
            if select.select([s.f], [], [], .02)[0]:
                try: s.buf += os.read(s.f, 65536)
                except BlockingIOError: pass
        return stop()

    def send(s, d):
        import select, termios
        k = 0
        while k < len(d):
            if select.select([], [s.f], [], 1)[1]: k += os.write(s.f, d[k: k + 1024])
        termios.tcdrain(s.f)


def look(P, out, want, mark):
    """waits for the demo, lets it run for two seconds, asks for its picture, compares"""
    import demo
    m = next(k for k, v in mark.items() if v == want); P.pump(3); P.buf.clear()                              # (what the USB bridge kept while nobody read)
    if not P.pump(200, lambda: re.search(m + rb"\r\n(f [^\n]*\n)?b\r\n", P.buf)): print(f"{want}: it did not come", flush=True); return 1
    P.pump(2); P.buf.clear()
    for _ in range(5):
        P.send(bytes(20000 if want == "mandel" else 8000))
        if P.pump(4, lambda: b"PIC " in P.buf): break
    whole = lambda: (i := P.buf.find(b"PIC ")) >= 0 and (j := P.buf.find(b"\r\n", i)) >= 0 and len(P.buf) >= j + 2 + 614400
    if not P.pump(90, whole): print(f"{want}: no whole picture", flush=True); return 1
    i = P.buf.find(b"PIC "); j = P.buf.find(b"\r\n", i); frame = int(bytes(P.buf[i + 4: j]).split()[0], 16); got = np.frombuffer(bytes(P.buf[j + 2: j + 2 + 614400]), "<u2").reshape(480, 640)
    np.save(f"{out}/{want}/board.npy", got); demo.HOSTFLAGS[:] = [f"-DREEL={END[want]}"]; cb, tie = demo.model(want, f"{out}/{want}", frame); bad = (got != cb) & ~tie
    print(f"{want}, frame {frame}: {bad.sum()} of {got.size} pixels differ from the model", flush=True); return int(bad.any())


def main():
    cmd, out = sys.argv[1], os.path.abspath(sys.argv[2])
    if cmd == "one": return one(sys.argv[2], os.path.abspath(sys.argv[3]))
    if cmd == "take":
        P = Port(sys.argv[2]); P.pump(.3); P.buf.clear(); subprocess.run([f"{HERE}/../prog.sh", "start"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); t = time.time()
        while time.time() - t < 10:
            P.send(bytes(200))
            if P.pump(0, lambda: b"pc\r\n" in P.buf) or P.pump(.001, lambda: b"pc\r\n" in P.buf): print(f"it waits for a program ({time.time() - t:.1f} s)"); return
        sys.exit(f"it did not answer: {bytes(P.buf[:80])!r}")
    if cmd == "build": return build(out, sys.argv[3:])
    order = open(f"{out}/order.txt").read().split(); P = Port(sys.argv[3])
    if cmd == "board":
        P.send(open(f"{out}/load.bin", "rb").read())
        if not P.pump(10, lambda: b"load\r\n" in P.buf): sys.exit(f"the loader did not start: {bytes(P.buf[:80])!r}")
        P.buf.clear(); P.send(struct.pack(">I", 0x253) + open(f"{out}/reel.blob", "rb").read())
        if not P.pump(10, lambda: re.search(rb"sum +\w+\r", P.buf)): sys.exit(f"no answer: {bytes(P.buf[:80])!r}")
        bad = int(re.search(rb"sum +(\w+)", P.buf)[1], 16); print("it runs" if not bad else f"wrong words: {bad:x}"); return int(bad != 0)
    import demo
    mark = {demo.MARK[d]: d for d in order}
    if cmd == "time":
        end = time.time() + float(sys.argv[4]) if len(sys.argv) > 4 else time.time() + 60; name = last = None; line = bytearray(); left = None; begun = time.time(); f0 = None
        while time.time() < end:
            if not P.pump(1, lambda: len(P.buf) > 0): continue
            now = time.time()
            for ch in bytes(P.buf):
                line.append(ch)
                if ch != 10: continue
                l = bytes(line).strip(); line.clear()
                if l == b"x": left = now
                elif l in mark: name = mark[l]
                elif l == b"b":
                    if left: print(f"{last or '?':8} -> {name or '?':8} {1000 * (now - left):6.0f} ms", flush=True)
                    last = name; left = None
            P.buf.clear()
        return
    if cmd == "look": return sum(look(P, out, d, mark) for d in sys.argv[4:] or order)


if __name__ == "__main__": sys.exit(main())
