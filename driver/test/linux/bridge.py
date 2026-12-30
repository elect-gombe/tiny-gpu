# SPDX-License-Identifier: MIT
# bridge.py FOLDER SIMULATOR MB: for each start of the guest's GPU (t_scene.c): its memory (MB: 8 or 256, as the simulator was built) and the registers' writes -> the simulated circuit -> the memory. Ends when FOLDER/stop is there
import sys, os, time, array, subprocess
W, SIM, MB = sys.argv[1:4]; SIZE = int(MB) << 20; PC = 65536; HOLE = 0x2FC000 // 4; k = 0; w = W + "/sim"; os.makedirs(w, exist_ok=True)
while True:
    while not os.path.exists(f"{W}/go{k:02d}"):
        if os.path.exists(W + "/stop"): sys.exit()
        time.sleep(.1)
    m = bytearray(SIZE); x = array.array("I", open(W + "/mem.idx", "rb").read()); b = open(W + "/mem.bin", "rb").read(); assert len(b) == PC * len(x)
    for n, a in enumerate(x): m[PC * a:PC * a + PC] = b[PC * n:PC * n + PC]
    m = array.array("I", bytes(m)); zero = bytes(256)
    out = []; last = False                                        # (zeros are left out where there are many)
    for a in [a for n in x for a in range(PC // 4 * n, PC // 4 * n + PC // 4, 64)]:
        b = m[a:a + 64]; some = b.tobytes() != zero
        if a % (PC // 4) == 0: last = False
        if some:
            if not last: out.append(f"@{a:x}")
            out += [f"{x:08x}" for x in b]
        last = some
    open(w + "/frame.hex", "w").write("\n".join(out) + "\n"); open(w + "/prog.hex", "w").write("".join(f"{x:08x}\n" for x in m[HOLE:HOLE + 4]))    # (the bench writes a program there: what is there already)
    open(w + "/cmds.txt", "w").write("c 0\n" + open(W + "/cmds.txt").read() + "c 1\n")
    for f in ("mem.hex", "fb.hex"):
        if os.path.exists(w + "/" + f): os.remove(w + "/" + f)
    t = time.time(); subprocess.run([SIM], cwd=w, stdout=open(f"{w}/log{k}.txt", "w"), stderr=subprocess.STDOUT); at = 0; old = m; m = array.array("I", bytes(SIZE))
    for l in open(w + "/mem.hex"):
        l = l.strip()
        if l[:1] == "@": at = int(l[1:], 16)
        elif l and l[0] != "/":
            if at < len(m): m[at] = 0 if "x" in l else int(l, 16)
            at += 1
    ch = [a for a in range(SIZE // PC) if m[PC // 4 * a:PC // 4 * a + PC // 4] != old[PC // 4 * a:PC // 4 * a + PC // 4]]
    open(W + "/mem.out", "wb").write(b"".join(m[PC // 4 * a:PC // 4 * a + PC // 4].tobytes() for a in ch)); open(W + "/mem.oux", "wb").write(array.array("I", ch).tobytes()); open(f"{W}/ok{k:02d}", "w"); print(f"start {k}: {time.time() - t:.0f} s", flush=True); k += 1
