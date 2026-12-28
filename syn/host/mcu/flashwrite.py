#!/usr/bin/env python3
"""flashwrite.py NEW.bin LAST.bin PORT: brings the board's flash from LAST.bin (what was written last, flash_image.py) to NEW.bin: only the sectors of 4096 bytes that differ, by the CPU on the chip
(flashwrite.cpp), at RATE baud. Then LAST.bin becomes NEW.bin. The circuit (below byte 0x100000) is not touched: if it differs, use prog.sh flash.
The board is started from its flash and asked to wait for a program (demos/reel.py take); --waits: it waits already (a circuit with the serial loader was just loaded). At the end it starts anew"""
import fcntl, os, re, shutil, struct, subprocess, sys, termios, time
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H + "/demos")
import demo, reel
S = 4096; PRE = b"\xff" * 60 + b"\x5a"; RATE = int(os.environ.get("RATE", "1000000"))


def frame(at, d=bytes(256)):
    w = struct.unpack(">64I", d); s = at
    for x in w: s = (s << 5 & 0xFFFFFFFF | s >> 27) + x & 0xFFFFFFFF
    return PRE + struct.pack(">66I", at, *w, ~s & 0xFFFFFFFF)


def main():
    a = [x for x in sys.argv[1:] if x != "--waits"]; new, old = (open(p, "rb").read() for p in a[:2]); pad = lambda b: b + b"\xff" * (-len(b) % S); new, old = pad(new), pad(old)
    ch = [i for i in range(0, len(new), S) if new[i: i + S] != old[i: i + S]]
    if any(i < 0x100000 for i in ch): sys.exit("the circuit is another one: prog.sh flash")
    if not ch: print("nothing to write"); return
    t0 = time.time(); out = os.path.dirname(os.path.abspath(a[0])); print(f"{len(ch)} sectors, about {7 + len(ch) * .15:.0f} s", flush=True)
    subprocess.run([f"{H}/mk.sh", f"{H}/flashwrite.cpp", f"{out}/flashwrite.hex", f"-DRATE={RATE}"], env=demo.ENV16, check=True, stdout=subprocess.DEVNULL)
    p = open(f"{out}/flashwrite.hex.bin", "rb").read(); p += bytes(demo.SIZE - len(p)); p = b"".join(p[i: i + 4][::-1] for i in range(0, len(p), 4))
    if "--waits" not in sys.argv: subprocess.run([sys.executable, f"{H}/demos/reel.py", "take", a[2]], check=True)
    P = reel.Port(a[2])
    P.send(bytes(64) + struct.pack(">I", 0x253) + p)
    time.sleep(.2)                                                            # (the USB bridge still has the last bytes)
    a2 = termios.tcgetattr(P.f); a2[2] |= termios.CSTOPB; termios.tcsetattr(P.f, termios.TCSANOW, a2); fcntl.ioctl(P.f, 0x80085402, struct.pack("Q", RATE))      # (IOSSIOSPEED: macOS)
    if not P.pump(5, lambda: re.search(rb"wel [^\n]*\n", P.buf)): sys.exit(f"the program did not start: {bytes(P.buf[:80])!r}")
    if re.search(rb"wel +0+ ", P.buf): sys.exit(f"the flash does not take it: {bytes(P.buf)!r}")
    rate = int(re.search(rb"wel((?: +[0-9a-f]+)+)", P.buf)[1].split()[3], 16) / .2667; er = pr = again = 0; t1 = time.time()
    for c in ch:
        for more in range(8):                                                 # erase; until it says so
            P.buf.clear(); P.send(frame(c + 1))
            if P.pump(.6, lambda: b"er  \r\n" in P.buf): break
        else: sys.exit(f"sector {c:x}: not erased, {bytes(P.buf)!r}")
        todo = [k for k in range(16) if new[c + 256 * k: c + 256 * k + 256] != b"\xff" * 256]       # (all ones: as erased)
        for more in range(8):
            P.buf.clear(); P.send(b"".join(frame(c + 256 * k, new[c + 256 * k: c + 256 * k + 256]) for k in todo) + frame(1))
            if P.pump(.6, lambda: b"\n" in P.buf) and (m := re.search(rb"got +(\w+) +(\w+) +(\w+)", P.buf)):
                todo = [k for k in todo if not int(m[1], 16) >> k & 1]
                if not todo: er += int(m[2], 16); pr += int(m[3], 16); break
            again += len(todo) or 1
        else: sys.exit(f"sector {c:x}: {bytes(P.buf)!r}")
    P.send(frame(2)); P.pump(.1); shutil.copyfile(a[0], a[1])
    print(f"written in {time.time() - t0:.1f} s, {time.time() - t1:.1f} s of it the sectors; a sector: {er / rate / len(ch) * 1000:.0f} ms to erase, {pr / rate / len(ch) * 1000:.1f} ms to write (the flash alone); {again} pages sent again", flush=True)
    subprocess.run([f"{H}/prog.sh", "start"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__": main()
