#!/usr/bin/env python3
"""How much faster than 63 MHz does a routed circuit still draw right on the board? ("No violation" in Gowin's report is not enough: docs/standalone-20k.md)
  margin.py route R_DIR F D     the same placement and constraints with clk_ser = 27 MHz * F / D (14/3 = 126, GPU 63 MHz; 44/9: 66): R_DIR/../mF_D (~2 min; R_DIR: a folder r_* of mac20.sh)
  margin.py build DIR DEMO..    the demos with -DSUM: they send four pairs of sums a frame, one of a lane, instead of pictures
  margin.py ref DIR NET.fs DEMO..        runs them on a circuit known to be good and keeps the sums
  margin.py run DIR NET.fs DEMO..        compares with those, frame by frame; one wrong pixel in a lane is found from the sums. NET.fs in a folder mF_D: at its clock (the serial line's rate goes with it)
PORT: the serial port. SEC (13): seconds a demo. The circuit goes into the SRAM, never into the flash. Do not kill it: the USB bridge may stop then."""
import array, collections, fcntl, functools, glob, json, os, re, subprocess, sys, time
print = functools.partial(print, flush=True); H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H); PN = 640 * 480 // 4
EDA = os.environ.get("EDA", "/Applications/GowinIDE.app/Contents/Resources/Gowin_EDA/IDE")

def route(r, f, d):
    r = os.path.abspath(r); o = os.path.join(os.path.dirname(r), f"m{f}_{d}"); os.makedirs(o, exist_ok=True); t = open(r + "/net.vg").read()
    for k, v in (("FBDIV_SEL", int(f) - 1), ("IDIV_SEL", int(d) - 1)):
        t, n = re.subn(rf"(defparam pll\.{k}=)\d+;", rf"\g<1>{v};", t); assert n == 1, k
    open(o + "/net.vg", "w").write(t)
    for q in ("x.sdc", "x.cst", "run.tcl"): open(f"{o}/{q}", "w").write(open(f"{r}/{q}").read())
    subprocess.run([EDA + "/bin/gw_sh", "run.tcl"], cwd=o, env={**os.environ, "DYLD_FRAMEWORK_PATH": EDA + "/lib", "DYLD_LIBRARY_PATH": EDA + "/lib"}, stdout=open(o + "/run.log", "w"), stderr=-2)
    print(o + "/prj/impl/pnr/net.fs", "made" if os.path.exists(o + "/prj/impl/pnr/net.fs") else "MISSING, see run.log")

def where(x, y):                                # the sums of a frame, right and wrong -> what is wrong in each lane
    x, y = ([int(q, 16) for q in v.split()] for v in (x, y)); o = []
    for l in range(4):
        ds, dr = ((x[2 * l + k] - y[2 * l + k]) & 0xFFFFFFFF for k in (0, 1))
        if not ds and not dr: continue
        s = ds - (ds >> 31 << 32); c = [n for n in range(1, PN + 1) if ds * n & 0xFFFFFFFF == dr] if ds and abs(s) < 65536 else []
        o.append(f"lane {l}: " + (f"pixel ({4 * ((PN - c[0]) % 160) + l}, {(PN - c[0]) // 160})" if c else "several"))
    return ", ".join(o)

def take(P, net):                               # the circuit into the SRAM, the PC's loader; the line is read all the time (a USB bridge that nobody read stopped until it had been unplugged)
    p = subprocess.Popen([os.path.join(H, "../prog.sh"), "sram", net], stdout=-3, stderr=-3)
    while p.poll() is None: P.pump(.1)
    P.pump(.1); P.buf.clear(); t = time.time(); ok = False
    while time.time() - t < 3 and not ok: P.send(bytes(200)); ok = P.pump(.001, lambda: b"pc\r\n" in P.buf)
    return ok

def run(what, D, net, demos):
    import reel
    port = os.environ.get("PORT") or glob.glob("/dev/cu.usbserial-*3171")[0]; sec = float(os.environ.get("SEC", 13)); net = os.path.abspath(net); m = re.search(r"/m(\d+)_(\d+)/", net); mul = int(m[1]) / int(m[2]) * 3 / 14 if m else 1
    assert os.path.exists(net), net
    P = reel.Port(port); fcntl.ioctl(P.f, 0x80085402, array.array("L", [int(115200 * mul)])); bad = 0
    for d in demos:
        for _ in range(3):                      # (the programmer fails now and then: the old program goes on then)
            if take(P, net): break
        else: print(f"{63 * mul:.2f} MHz {d}: does not answer"); bad += 1; continue
        time.sleep(.1); P.buf.clear(); P.send(open(f"{D}/{d}/{d}.bin", "rb").read()); P.pump(sec); r = collections.defaultdict(set)
        for q in re.finditer(rb"s +([0-9a-f]{8})((?: [0-9a-f]{8}){8})\r\n", bytes(P.buf)): r[int(q[1], 16)].add(q[2].decode().strip())
        f = f"{D}/{d}/sums.json"
        if what == "ref": json.dump({k: sorted(v) for k, v in r.items()}, open(f, "w")); print(d, len(r), "frames kept"); continue
        ref = {int(k): v[0] for k, v in json.load(open(f)).items()}; n = [k for k in r if k in ref]; w = [k for k in n if r[k] != {ref[k]}]; bad += len(w) + (not n)
        print(f"{63 * mul:.2f} MHz {d}: {len(n)} frames compared, {len(w)} wrong" + ("" if n else " (NOTHING CAME)")); [print("  frame", k, "|", " / ".join(where(v, ref[k]) for v in r[k] if v != ref[k])) for k in w[:8]]
    take(P, net); return bad                    # (it waits for a program now and sends nothing)

if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] not in ("route", "build", "ref", "run"): sys.exit(__doc__)
    if a[0] == "route": route(*a[1:4])
    elif a[0] == "build":
        import demo
        for d in a[2:]: os.makedirs(f"{a[1]}/{d}", exist_ok=True); demo.build(d, f"{a[1]}/{d}", "-DSUM")
    else: sys.exit(1 if run(a[0], a[1], a[2], a[3:]) else 0)
