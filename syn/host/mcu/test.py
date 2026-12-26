#!/usr/bin/env python3
"""rv_min.sv against a model: random programs of all instructions it has (jumps go forward, so each one ends), registers and memory compared. python3 syn/host/mcu/test.py [N programs, default 300]"""
import os, random, subprocess, sys
H = os.path.dirname(os.path.abspath(__file__)); W = os.path.join(H, "../../build/mcu"); os.makedirs(W, exist_ok=True); M = 0xFFFFFFFF; s = lambda x: x - (1 << 32) if x >> 31 else x
TB = """`timescale 1ns/1ns
module tb; reg clk = 0; always #5 clk = !clk; reg rst = 1; wire iw, ir; wire [9:0] ia; wire [31:0] id; reg [31:0] io [0:255]; reg [3:0] r = 1; integer i, n, p, f; reg [255:0] nm;
always @(posedge clk) r <= {r[2:0], r[3] ^ r[2]}; wire rdy = r[0] & r[1];
rv_min u (.clk(clk), .reset(rst), .io_we(iw), .io_re(ir), .io_a(ia), .io_d(id), .io_q(io[ia[9:2]]), .io_ready(rdy)); always @(posedge clk) if (iw && rdy) io[ia[9:2]] <= id;
initial begin f = $fopen("out.txt", "w"); for (p = 0; p < `N; p = p + 1) begin rst = 1; $sformat(nm, "p%0d.hex", p); $readmemh(nm, u.m); for (i = 0; i < 256; i = i + 1) io[i] = i * 32'h01010101; repeat (3) @(posedge clk); #1 rst = 0; n = 0;
while (!(u.st == 0 && u.pc == 9'd511) && n < 60000) begin @(posedge clk); #1 n = n + 1; end for (i = 0; i < 512; i = i + 1) $fwrite(f, "%08x ", u.m[i]); for (i = 0; i < 256; i = i + 1) $fwrite(f, "%08x ", io[i]); $fwrite(f, "%0d\\n", n); end $finish; end endmodule"""
def program(rng):
    """code from word 32 on up to 382, data 384 .. 510; x1: data, x2: the registers outside"""
    c = []; R = lambda: rng.randrange(3, 32); D = lambda: rng.choice([0, *range(3, 32)])
    lui = lambda rd, v: c.append(v & 0xFFFFF000 | rd << 7 | 0x37); addi = lambda rd, rs, v: c.append((v & 0xFFF) << 20 | rs << 15 | rd << 7 | 0x13)
    addi(1, 0, 384 * 4); lui(2, 0x80000000)
    for r in range(3, 32):
        v = rng.choice([0, 1, M, 1 << 31, rng.getrandbits(32), rng.getrandbits(5)]); lui(r, v + 0x800 & M); addi(r, r, v)
    while len(c) < 340:
        k = rng.randrange(12); a, b, d = R(), R(), D()
        if k < 4: f = rng.randrange(8); c.append((rng.choice([0, 32]) if f in (0, 5) else 0) << 25 | b << 20 | a << 15 | f << 12 | d << 7 | 0x33)
        elif k < 7:
            f = rng.randrange(8); i = rng.getrandbits(12); i = i & 31 | (rng.choice([0, 1024]) if f == 5 else 0) if f in (1, 5) else i; c.append(i << 20 | a << 15 | f << 12 | d << 7 | 0x13)
        elif k == 7: c.append(rng.getrandbits(20) << 12 | d << 7 | rng.choice([0x37, 0x17]))
        elif k == 8: i = 4 * rng.randrange(100); c.append(i << 20 | rng.choice([1, 2]) << 15 | 2 << 12 | d << 7 | 3)
        elif k == 9: i = 4 * rng.randrange(100); c.append(i >> 5 << 25 | b << 20 | rng.choice([1, 2]) << 15 | 2 << 12 | (i & 31) << 7 | 0x23)
        elif k == 10: i = 4 * rng.randrange(1, 5); c.append((i >> 5 & 63) << 25 | b << 20 | a << 15 | rng.choice([0, 1, 4, 5, 6, 7]) << 12 | (i >> 1 & 15) << 8 | 0x63)
        elif rng.random() < .5: i = 4 * rng.randrange(1, 5); c.append((i >> 1 & 1023) << 21 | d << 7 | 0x6F)
        else: r = rng.randrange(2); i = 4 * (32 + len(c) + rng.randrange(1, 5)) - 1536 * r; c.append((i & 0xFFF) << 20 | r << 15 | d << 7 | 0x67)      # JALR d, from x0 or x1
    c += [0x13] * 8; at = 32 + len(c); j = (511 - at) * 4; c.append((j >> 1 & 1023) << 21 | (j >> 11 & 1) << 20 | 0x6F); m = [0] * 32 + c; return m + [rng.getrandbits(32) if x >= 384 else 0 for x in range(len(m), 512)]
def run(m):
    m = list(m); io = [i * 0x01010101 & M for i in range(256)]; pc = 32; n = 0
    while pc != 511:
        w = m[pc]; op, rd, f, a, b = w & 127, w >> 7 & 31, w >> 12 & 7, m[w >> 15 & 31], m[w >> 20 & 31]; I = (w >> 20) - (w >> 31 << 12); v = None; nx = pc + 1; n += 1
        if op in (0x33, 0x13):
            y = b if op == 0x33 else I & M; alt = w >> 30 & 1
            v = [a - y if alt and op == 0x33 else a + y, a << (y & 31), s(a) < s(y), a < y, a ^ y, (s(a) if alt else a) >> (y & 31), a | y, a & y][f]
        elif op == 0x37: v = w & 0xFFFFF000
        elif op == 0x17: v = (w & 0xFFFFF000) + 4 * pc
        elif op == 3: x = a + I & M; v = io[x >> 2 & 255] if x >> 31 else m[x >> 2 & 511]
        elif op == 0x23:
            x = a + ((w >> 25) - (w >> 31 << 7) << 5 | w >> 7 & 31) & M
            if x >> 31: io[x >> 2 & 255] = b
            else: m[x >> 2 & 511] = b
        elif op == 0x63:
            if [a == b, a != b, 0, 0, s(a) < s(b), s(a) >= s(b), a < b, a >= b][f]: nx = pc + ((w >> 25 & 63) << 3 | (w >> 9 & 7)) - (w >> 31 << 10 if w >> 31 else 0)
        elif op == 0x6F: v = 4 * pc + 4; o = (w >> 31) << 20 | (w >> 12 & 255) << 12 | (w >> 20 & 1) << 11 | (w >> 21 & 1023) << 1; nx = pc + ((o - (o >> 20 << 21)) >> 2)
        elif op == 0x67: v = 4 * pc + 4; nx = (a + I & M) >> 2 & 511
        if v is not None and rd: m[rd] = int(v) & M
        pc = nx & 511; assert n < 5000
    return m, io, n
if __name__ == "__main__":
    N = int(sys.argv[1]) if len(sys.argv) > 1 else 300; rng = random.Random(1); ps = [program(rng) for _ in range(N)]
    for i, p in enumerate(ps): open(f"{W}/p{i}.hex", "w").write("\n".join(f"{x:08x}" for x in p))
    open(f"{W}/tb.v", "w").write(TB); subprocess.run(["iverilog", "-g2012", f"-DN={N}", "-o", f"{W}/t.vvp", f"{W}/tb.v", f"{H}/rv_min.sv"], check=True); subprocess.run(["vvp", "t.vvp"], cwd=W, check=True, stdout=subprocess.DEVNULL)
    bad = cyc = ins = 0
    for i, (p, l) in enumerate(zip(ps, open(f"{W}/out.txt"))):
        l = l.split(); g = [int(x, 16) if "x" not in x else -1 for x in l[:768]]; m, io, n = run(p); cyc += int(l[768]); ins += n; d = [(k, x, y) for k, (x, y) in enumerate(zip(g, m + io)) if x != y]
        if d: bad += 1; bad < 4 and print("program", i, "word, circuit, model", [(k, hex(x), hex(y)) for k, x, y in d[:4]])
    for i in range(N): os.remove(f"{W}/p{i}.hex")
    print(f"{'PASS' if not bad else 'FAIL'}: {N} programs, {ins} instructions, {cyc / ins:.2f} cycles each, mismatches={bad}"); sys.exit(bad > 0)
