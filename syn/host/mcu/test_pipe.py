#!/usr/bin/env python3
"""rv_pipe.sv against a model: random programs (rv32i_zmmul and the floats (FPU=0: without), jumps go forward) whose data (four or more lines for a set's two ways) shares the cache's sets with the code, and which write little functions and call them; at the end the program itself stores its registers and
sends every line back, then the SDRAM is compared. The SDRAM and the outside answer after random times. python3 syn/host/mcu/test_pipe.py [N programs, default 300]"""
import os, random, re, subprocess, sys
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H); import rvf; FP = os.environ.get("FPU", "1") == "1"; W = os.path.join(H, "../../build/mcu/p" + (sys.argv[2] if len(sys.argv) > 2 else "1")); os.makedirs(W, exist_ok=True); M = 0xFFFFFFFF; s = lambda x: x - (1 << 32) if x >> 31 else x
START = 0x1000; NW = 8192; DATA = [0x0000, 0x3000, 0x4000]; CODE = [0x6000, 0x6800, 0x7000]; REGS = 0x5000; END = 0x7800
TB = """`timescale 1ns/1ns
module tb; reg clk = 0; always #5 clk = !clk; reg rst = 1; wire iw, ir; wire [9:0] ia; wire [31:0] id; reg [31:0] io [0:255]; reg [31:0] mem [0:8191]; reg [3:0] r = 1; integer i, n, p, f; reg [255:0] nm; reg [31:0] ioq; always @(posedge clk) ioq <= io[ia[9:2]];
always @(posedge clk) r <= {r[2:0], r[3] ^ r[2]}; wire rdy = r[0] & r[1];
wire rq, we; wire [20:0] ad; reg ack = 0, wn = 0, wn1 = 0, rv = 0, dn = 0; wire [31:0] wd; reg [31:0] rd; reg [12:0] b, wb; reg bw; reg [5:0] c = 0; reg go = 0; reg fin = 0; integer fills = 0, wbs = 0;
rv_pipe #(.START(23'h1000), .BOOT(64), .FPU(`FPU)) u (.clk(clk), .reset(rst), .io_we(iw), .io_re(ir), .io_a(ia), .io_d(id), .io_q(ioq), .io_ready(rdy),
  .m_req(rq), .m_we(we), .m_addr(ad), .m_ack(ack), .m_wr_next(wn), .m_wdata(wd), .m_rd_valid(rv), .m_rdata(rd), .m_done(dn));
always @(posedge clk) if (iw && rdy) begin if (ia == 10'h3FC) fin <= 1; else io[ia[9:2]] <= id; end
always @(posedge clk) begin ack <= 0; wn <= 0; rv <= 0; dn <= 0; rd <= 32'hx; wn1 <= wn; if (wn1) begin mem[wb] <= wd; wb <= wb + 1; end
  if (!go) begin if (rq && !ack && !rst && $urandom % 4 == 0) begin ack <= 1; go <= 1; b <= ad[12:0]; wb <= ad[12:0]; bw <= we; c <= 0; if (we) wbs = wbs + 1; else fills = fills + 1; if (ad[20:13] != 0 || ad[2:0] != 0) begin if (!fin) $display("program %0d: address %x at cycle %0d", p, ad, n); fin <= 1; end end end
  else if (c == 8) begin if ($urandom % 2 == 0 && !wn && !wn1) begin dn <= 1; go <= 0; end end
  else if ($urandom % 4 != 0) begin if (bw) wn <= 1; else begin rv <= 1; rd <= mem[b + c]; end c <= c + 1; end end
initial begin f = $fopen("outp.txt", "w"); for (p = 0; p < `N; p = p + 1) begin rst = 1; $sformat(nm, "q%0d.hex", p); $readmemh(nm, mem); for (i = 0; i < 256; i = i + 1) io[i] = i * 32'h01010101; for (i = 0; i < 64; i = i + 1) begin u.tag0[i] = 0; u.tag1[i] = 0; u.ct0[i] = 0; u.ct1[i] = 0; end go = 0; repeat (3) @(posedge clk); fills = 0; wbs = 0; #1 rst = 0; fin = 0; n = 0;
while (!fin && n < 200000) begin @(posedge clk); #1 n = n + 1; end repeat (3) @(posedge clk); for (i = 0; i < 8192; i = i + 1) $fwrite(f, "%08x ", mem[i]); for (i = 0; i < 255; i = i + 1) $fwrite(f, "%08x ", io[i]); $fwrite(f, "%0d %0d %0d\\n", n, fills, wbs); end $finish; end endmodule"""
def program(rng):
    c = []; R = lambda: rng.randrange(5, 32); D = lambda: rng.choice([0, *range(5, 32)]); LAST = [5]
    lui = lambda rd, v: c.append(v & 0xFFFFF000 | rd << 7 | 0x37); addi = lambda rd, rs, v: c.append((v & 0xFFF) << 20 | rs << 15 | rd << 7 | 0x13)
    st = lambda rs, base, i, f=2: c.append((i >> 5 & 127) << 25 | rs << 20 | base << 15 | f << 12 | (i & 31) << 7 | 0x23)
    br = lambda a, b, f, o: c.append((o >> 12 & 1) << 31 | (o >> 5 & 63) << 25 | b << 20 | a << 15 | f << 12 | (o >> 1 & 15) << 8 | (o >> 11 & 1) << 7 | 0x63)
    d1, d2 = rng.sample(DATA, 2); lui(1, d1 + 0x1000); addi(1, 1, -0x800); lui(3, d2 + 0x1000); addi(3, 3, -0x800); OFF = lambda: rng.choice([rng.randrange(64), 1024 + rng.randrange(64) - 2048 * rng.randrange(2), rng.randrange(-2048, 2044)]); lui(2, 0x80000000); lui(4, 0x40000000)
    c.append(1 << 20 | 4 << 15 | 4 << 7 | 0x33)      # x4 = x1 with bit 30: stores there send lines back
    for r in range(5, 32):
        v = rng.choice([0, 1, M, 1 << 31, rng.getrandbits(32), rng.getrandbits(5)]); lui(r, v + 0x800 & M); addi(r, r, v)
    n = rng.choice([100, 400, 900]); smc = rng.choice([0, .02, .1]); J = []; JR = []; SEC = set()       # jumps still to be written: none may land between an AUIPC and its JALR
    LF = [0]; share = rng.choice([0, .3, .7]) if FP else 0; FR = lambda: LF[0] if rng.random() < .35 else rng.randrange(32)
    if FP:
        for r in range(32): v = rvf.num(rng); lui(5, v + 0x800 & M); addi(5, 5, v); c.append(0xF0000053 | 5 << 15 | r << 7)
    n += len(c)
    FN = [x + 32 * rng.randrange(64) for x in CODE] + [CODE[0] + 4 * rng.randrange(500)]; made = {}
    def function():                                 # writes a function (x31: where, x30: its words, x29: back), calls it; or calls the last one written there
        at = len(c); f = rng.choice(FN); new = f not in made or rng.random() < .7; lui(31, f + 0x800); addi(31, 31, (f & 0xFFF) - (0x1000 if f & 0x800 else 0))
        if new:
            w = [rng.randrange(4096) << 20 | (d := R() if (k := rng.random()) < .9 else 5) << 15 | rng.choice([0, 4, 6]) << 12 | min(d, 28) << 7 | 0x13 for _ in range(rng.randrange(1, 7))] + [29 << 15 | 0x67]; made[f] = 1
            for i in (range(len(w)) if rng.random() < .5 else reversed(range(len(w)))): lui(30, w[i] + 0x800 & M); addi(30, 30, w[i] & 0xFFF); st(30, 31, 4 * i)
            for z in range(rng.randrange(2, 5)): c.append(0x13)
            if rng.random() < .2: lui(30, 0x40000000); c.append(30 << 20 | 31 << 15 | 30 << 7 | 0x33); st(0, 30, 0)          # its first line is sent back
        c.append(31 << 15 | 29 << 7 | 0x67); SEC.update(range(at + 1, len(c)))
    def patch():                                    # a function whose store writes the third instruction behind it, called several times: from the second call on the old one is in the code cache
        at = len(c); f = rng.choice(CODE) + 4 * rng.randrange(440); p = rng.randrange(8); lui(31, f + 0x800); addi(31, 31, (f & 0xFFF) - (0x1000 if f & 0x800 else 0)); made.clear()
        t = 4 * (p + 3); w = [0x13] * p + [30 << 20 | 31 << 15 | 2 << 12 | (t & 31) << 7 | (t >> 5) << 25 | 0x23, 0x13, 0x13, 0x13, 29 << 15 | 0x67]; r = R() % 24 + 5
        for i in range(len(w)): lui(30, w[i] + 0x800 & M); addi(30, 30, w[i] & 0xFFF); st(30, 31, 4 * i)
        for z in range(4): c.append(0x13)
        for z in range(3): v = rng.randrange(4096) << 20 | r << 15 | r << 7 | 0x13; lui(30, v + 0x800 & M); addi(30, 30, v & 0xFFF); c.append(31 << 15 | 29 << 7 | 0x67)
        SEC.update(range(at + 1, len(c)))
    while len(c) < n:
        if rng.random() < smc: (patch if rng.random() < .3 else function)(); continue
        if rng.random() < share:
            k = rng.randrange(16); a, b, d, e = FR(), FR(), rng.randrange(32), FR(); g, h = R(), D(); w = lambda f5, f3, rs2=None, rs1=None, rd=None: c.append(f5 << 27 | (b if rs2 is None else rs2) << 20 | (a if rs1 is None else rs1) << 15 | f3 << 12 | (d if rd is None else rd) << 7 | 0x53)
            if k < 3: w(rng.randrange(2), 7); LF[0] = d
            elif k < 5: w(2, 7); LF[0] = d
            elif k < 7: c.append(e << 27 | b << 20 | a << 15 | 7 << 12 | d << 7 | 0x43 | rng.randrange(4) << 2); LF[0] = d
            elif k == 7: w(4, rng.randrange(3)); LF[0] = d
            elif k == 8: w(rng.randrange(2), 7); LF[0] = d
            elif k == 9: w(20, rng.randrange(3), rd=h); LAST[0] = h or 5
            elif k == 10: w(24, 1, rng.randrange(2), rd=h); LAST[0] = h or 5
            elif k == 11: w(26, 7, rng.randrange(2), g); LF[0] = d
            elif k == 12: w(28, 0, 0, rd=h); LAST[0] = h or 5
            elif k == 13: w(30, 0, 0, g); LF[0] = d
            else:
                B = rng.choice([1, 1, 3]); i = (OFF() & ~3) & 0xFFF
                if k == 14: c.append(i << 20 | B << 15 | 2 << 12 | d << 7 | 0x07); LF[0] = d
                else: c.append((i >> 5 & 127) << 25 | a << 20 | B << 15 | 2 << 12 | (i & 31) << 7 | 0x27)
            continue
        k = rng.randrange(14); a, b, d = [LAST[0] if rng.random() < .4 else R() for _ in range(2)] + [D()]; LAST[0] = d or a
        if k < 4:
            f = rng.randrange(8); m = rng.random() < .3 and f < 4
            c.append((1 if m else rng.choice([0, 32]) if f in (0, 5) else 0) << 25 | b << 20 | a << 15 | f << 12 | d << 7 | 0x33)
        elif k < 7:
            f = rng.randrange(8); i = rng.getrandbits(12); i = i & 31 | (rng.choice([0, 1024]) if f == 5 else 0) if f in (1, 5) else i; c.append(i << 20 | a << 15 | f << 12 | d << 7 | 0x13)
        elif k == 7: c.append(rng.getrandbits(20) << 12 | d << 7 | rng.choice([0x37, 0x17]))
        elif k in (8, 9):
            B = rng.choice([1, 1, 3, 3, 2]); f = 2 if B == 2 else rng.choice([0, 1, 2, 2, 4, 5]); i = rng.randrange(200) << 2 if B == 2 else OFF(); i &= 0xFFF & ~((1 << (f & 3)) - 1); c.append(i << 20 | B << 15 | f << 12 | d << 7 | 3)
        elif k in (10, 11):
            B = rng.choice([1, 1, 3, 3, 2, 4] if rng.random() < .5 else [1, 3]); f = 2 if B in (2, 4) else rng.choice([0, 1, 2, 2]); i = rng.randrange(200) << 2 if B == 2 else OFF(); st(b, B, i & ~((1 << f) - 1) & 0xFFF, f)
        elif k == 12: J.append((len(c), 0, a, b, rng.choice([0, 1, 4, 5, 6, 7]), rng.randrange(1, 12))); c.append(0)
        elif rng.random() < .5: J.append((len(c), 1, d, 0, 0, rng.randrange(1, 12))); c.append(0)
        else: c.append(0x17 | d << 7 if d else 0x17 | 5 << 7); q = d or 5; SEC.add(len(c)); i = 4 * rng.randrange(2, 12); JR.append((len(c), i)); c.append(i << 20 | q << 15 | D() << 7 | 0x67)                # AUIPC, JALR
    c += [0x13] * 48
    assert 4 * len(c) + START < DATA[1]
    for at, i in JR:
        while at - 1 + i // 4 in SEC: c[at] += 4 << 20; i += 4
    for at, k, a, b, f, o in J:
        while at + o in SEC: o += 1
        i = 4 * o
        if k: c[at] = (i >> 1 & 1023) << 21 | a << 7 | 0x6F
        else: e = c[at + 1:]; del c[at:]; br(a, b, f, i); c += e
    lui(3, REGS)
    for r in [1, 2, *range(4, 32)]: st(r, 3, 4 * r)
    if FP:
        for r in range(32): i = 128 + 4 * r; c.append(i >> 5 << 25 | r << 20 | 3 << 15 | 2 << 12 | (i & 31) << 7 | 0x27)
    lui(1, 0x40000000); lui(3, 0x40000000 + END); st(0, 1, 0); addi(1, 1, 32); br(1, 3, 1, -8); st(0, 2, 0x3FC); c.append(0x6F)
    m = [0] * NW; m[START // 4:START // 4 + len(c)] = c
    m[CODE[0] // 4:END // 4] = [29 << 15 | 0x67] * ((END - CODE[0]) // 4)      # (a jump may have left a function's writing out)
    for x in DATA:
        for i in range(1024): m[x // 4 + i] = rng.getrandbits(32)
    return m
def run(m):
    m = list(m); x = [0] * 32; fr = [0] * 32; io = [i * 0x01010101 & M for i in range(255)]; pc = START; n = 0
    while 1:
        w = m[pc >> 2]; op, rd, f, a, b = w & 127, w >> 7 & 31, w >> 12 & 7, x[w >> 15 & 31], x[w >> 20 & 31]; I = (w >> 20) - (w >> 31 << 12); v = None; nx = pc + 4; n += 1
        if op == 0x33 and w >> 25 == 1: v = [a * b, s(a) * s(b) >> 32, s(a) * b >> 32, a * b >> 32][f]
        elif op in (0x33, 0x13):
            y = b if op == 0x33 else I & M; alt = w >> 30 & 1
            v = [a - y if alt and op == 0x33 else a + y, a << (y & 31), s(a) < s(y), a < y, a ^ y, (s(a) if alt else a) >> (y & 31), a | y, a & y][f]
        elif op == 0x37: v = w & 0xFFFFF000
        elif op == 0x17: v = (w & 0xFFFFF000) + pc
        elif op == 3:
            A = a + I & M; v = io[A >> 2 & 255] if A >> 31 else m[(A & 0x7FFFFF) >> 2]; v = v >> 8 * (A & 3) if f & 3 < 2 else v
            if f & 3 == 0: v = (v & 255) - (0 if f & 4 else (v & 128) << 1)
            elif f & 3 == 1: v = (v & 65535) - (0 if f & 4 else (v & 32768) << 1)
        elif op == 0x23:
            A = a + ((w >> 25) - (w >> 31 << 7) << 5 | w >> 7 & 31) & M
            if A >> 31:
                if A & 1023 == 0x3FC: return m, io, n
                io[A >> 2 & 255] = b
            elif not A >> 30: k = [255, 65535, M][f] << 8 * (A & 3); m[A >> 2] = m[A >> 2] & ~k | b << 8 * (A & 3) & k
        elif op == 0x63:
            o = (w >> 25 & 63) << 5 | (w >> 8 & 15) << 1 | (w >> 7 & 1) << 11; o -= (w >> 31) << 12
            if [a == b, a != b, 0, 0, s(a) < s(b), s(a) >= s(b), a < b, a >= b][f]: nx = pc + o
        elif op == 0x6F: v = pc + 4; o = (w >> 31) << 20 | (w >> 12 & 255) << 12 | (w >> 20 & 1) << 11 | (w >> 21 & 1023) << 1; nx = pc + o - (o >> 20 << 21)
        elif op == 0x07: fr[rd] = m[(a + I & 0x7FFFFF) >> 2]
        elif op == 0x27: m[(a + ((w >> 25) - (w >> 31 << 7) << 5 | w >> 7 & 31) & 0x7FFFFF) >> 2] = fr[w >> 20 & 31]
        elif op & 0x73 == 0x43: fr[rd] = rvf.fma(fr[w >> 15 & 31], fr[w >> 20 & 31], fr[w >> 27], op >> 3 & 1, op >> 2 & 1)
        elif op == 0x53:
            k = w >> 27; r2 = w >> 20 & 31; p, q = fr[w >> 15 & 31], fr[r2]
            if k < 2: fr[rd] = rvf.fma(p, 0x3F800000, q, 0, k)
            elif k == 2: fr[rd] = rvf.fma(p, q, 0, mul=1)
            elif k == 4: fr[rd] = rvf.sgn(p, q, f)
            elif k == 20: v = [rvf.key(p) <= rvf.key(q), rvf.key(p) < rvf.key(q), rvf.key(p) == rvf.key(q)][f]
            elif k == 24: v = rvf.ftoi(p)
            elif k == 26: fr[rd] = rvf.itof(a, r2)
            elif k == 28: v = p
            elif k == 30: fr[rd] = a
            else: assert 0
        elif op == 0x67: v = pc + 4; nx = a + I & 0x7FFFFC
        if v is not None and rd: x[rd] = int(v) & M
        pc = nx; assert n < 20000
if __name__ == "__main__":
    N = int(sys.argv[1]) if len(sys.argv) > 1 else 300; rng = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 1); ps = [program(rng) for _ in range(N)]
    for i, p in enumerate(ps): open(f"{W}/q{i}.hex", "w").write("\n".join(f"{x:08x}" for x in p))
    net = os.environ.get("NET"); tb = TB; src = [f"{H}/rv_pipe.sv"]
    if net:                                      # the synthesised CPU (START = 23'h1000, BOOT = 64) with Gowin's cell models; its tags cannot be cleared from here, so one program a run
        assert N == 1; tb = re.sub(r"rv_pipe #\(.*?\) u \(", "GSR GSR (.GSRI(1'b1)); rv_pipe u (", TB); tb = re.sub(r"for \(i = 0; i < 64; i = i \+ 1\) begin u\..*? end", "", tb); src = [net, os.environ["LIB"]]
    open(f"{W}/tbp.v", "w").write(tb); subprocess.run(["iverilog", "-g2012", "-s", "tb", f"-DN={N}", f"-DFPU={int(FP)}", "-o", f"{W}/tp.vvp", f"{W}/tbp.v", *src], check=True); subprocess.run(["vvp", "tp.vvp"], cwd=W, check=True, timeout=900)
    bad = cyc = ins = fi = wb = 0
    for i, (p, l) in enumerate(zip(ps, open(f"{W}/outp.txt"))):
        l = l.split(); g = [int(x, 16) if "x" not in x else -1 for x in l[:NW + 255]]; m, io, n = run(p); cyc += int(l[-3]); fi += int(l[-2]); wb += int(l[-1]); ins += n; d = [(k, x, y) for k, (x, y) in enumerate(zip(g, m + io)) if x != y]
        if d or len(l) != NW + 258: bad += 1; bad < 4 and print("program", i, "cycles", l[-3], "wrong", len(d), "byte address, circuit, model", [(hex(4 * k), hex(x), hex(y)) for k, x, y in d[:6]])
    for i in range(N): os.remove(f"{W}/q{i}.hex")
    print(f"{'PASS' if not bad else 'FAIL'}: {N} programs, {ins} instructions, {cyc / ins:.2f} cycles each (slow memory), {fi} lines read, {wb} written, mismatches={bad}"); sys.exit(bad > 0)
