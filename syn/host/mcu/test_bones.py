#!/usr/bin/env python3
"""bones.c on rv_pipe.sv with random bones: cycles and instructions a bone, the matrices against floating point. python3 syn/host/mcu/test_bones.py [cycles until the SDRAM's first word, default 14]"""
import glob, math, os, random, struct, subprocess, sys
H = os.path.dirname(os.path.abspath(__file__)); L = int(sys.argv[1]) if len(sys.argv) > 1 else 14; W = os.path.join(H, f"../../build/mcu/bones{L}{os.environ.get('OPT', '')}"); os.makedirs(W, exist_ok=True); N = 125; rng = random.Random(3)
TB = """`timescale 1ns/1ns
module tb; reg clk = 0; always #5 clk = !clk; reg rst = 1; wire iw, ir; wire [9:0] ia; wire [31:0] id; reg [31:0] mem [0:8191]; integer n = 0, i, f, ins = 0, fills = 0, t0, i0, f0;
wire rq, we; wire [20:0] ad; reg ack = 0, wn = 0, wn1 = 0, rv = 0, dn = 0; wire [31:0] wd; reg [31:0] rd; reg [12:0] b, wb; reg bw; integer c = 0; reg go = 0;
rv_pipe #(.START(23'h1000), .BOOT(64)) u (.clk(clk), .reset(rst), .io_we(iw), .io_re(ir), .io_a(ia), .io_d(id), .io_q(0), .io_ready(1'b1), .m_req(rq), .m_we(we), .m_addr(ad), .m_ack(ack), .m_wr_next(wn), .m_wdata(wd), .m_rd_valid(rv), .m_rdata(rd), .m_done(dn));
always @(posedge clk) begin n <= n + 1; if (u.d_go && !u.jump) ins <= ins + 1; ack <= 0; wn <= 0; rv <= 0; dn <= 0; wn1 <= wn; if (wn1) begin mem[wb] <= wd; wb <= wb + 1; end
  if (!go) begin if (rq && !ack) begin ack <= 1; go <= 1; b <= ad[12:0]; wb <= ad[12:0]; bw <= we; c <= 0; if (!we) fills <= fills + 1; end end
  else begin c <= c + 1; if (c >= `L - 3 && c < `L + 5) begin if (bw) wn <= 1; else begin rv <= 1; rd <= mem[b + c - `L + 3]; end end if (c == `L + 7) begin dn <= 1; go <= 0; end end
  if (iw && ia == 4 && id == 1) begin t0 = n; i0 = ins; f0 = fills; end
  if (iw && ia == 4 && id == 2) $display("%0d %0d %0d", n - t0, ins - i0, fills - f0);
  if (iw && ia == 10'h3FC || n > 2000000) begin f = $fopen("mem.txt", "w"); for (i = 0; i < 8192; i = i + 1) $fwrite(f, "%08x\\n", mem[i]); $fclose(f); $finish; end end
initial begin $readmemh("m.hex", mem); for (i = 0; i < 64; i = i + 1) begin u.tag0[i] = 0; u.tag1[i] = 0; u.ct0[i] = 0; u.ct1[i] = 0; end #22 rst = 0; end endmodule"""
def nrm(q): l = math.sqrt(sum(x * x for x in q)); return [x / l for x in q]
def mul(a, b): x, y, z, w = a; p, q, r, s = b; return [w*p + x*s + y*r - z*q, w*q - x*r + y*s + z*p, w*r + x*q - y*p + z*s, w*s - x*p - y*q - z*r]
def mat(q): x, y, z, w = q; return [[1-2*(y*y+z*z), 2*(x*y-w*z), 2*(x*z+w*y)], [2*(x*y+w*z), 1-2*(x*x+z*z), 2*(y*z-w*x)], [2*(x*z-w*y), 2*(y*z+w*x), 1-2*(x*x+y*y)]]
K = [[], []]; B = []
for i in range(N):
    q = nrm([rng.gauss(0, 1) for _ in range(4)]); r = nrm([x + rng.gauss(0, .12) for x in q]); s = rng.choice([1, -1]); K[0].append([round(x * 16383) for x in q]); K[1].append([round(s * x * 16383) for x in r]); B.append([rng.randrange(-300, 300) for _ in range(3)] + [max(i - rng.randrange(1, 6), 0) if i else -1])
a = lambda n, t, v: f"const {t} {n}[{N}] = {{" + ",".join(x for x in v) + "};\n"
open(f"{W}/d.c", "w").write("typedef struct { short q[4]; } key; typedef struct { short off[3]; short parent; } bone;\n" + a("K0", "key", ["{{%d,%d,%d,%d}}" % tuple(x) for x in K[0]]) + a("K1", "key", ["{{%d,%d,%d,%d}}" % tuple(x) for x in K[1]]) + a("B", "bone", ["{{%d,%d,%d},%d}" % tuple(x) for x in B]))
open(f"{W}/c.S", "w").write(".section .text.start\n.globl _start\n_start: li sp, 0x7ff0\n call main\n")
open(f"{W}/l.ld", "w").write("SECTIONS { . = 0x1000; .all : { *(.text.start) *(.text*) *(.rodata*) *(.srodata*) *(.data*) *(.sdata*) . = ALIGN(32); *(.bss*) *(.sbss*) *(COMMON) } }")
G = sorted(glob.glob(os.path.expanduser("~/.espressif/tools/riscv32-esp-elf/*/riscv32-esp-elf/bin/riscv32-esp-elf-gcc")))[-1]
subprocess.run([G, "-march=rv32i_zmmul", "-mabi=ilp32", os.environ.get("OPT", "-O2"), "-ffreestanding", "-nostdlib", "-nostartfiles", "-T", f"{W}/l.ld", "-Wl,--build-id=none", "-Wl,--no-warn-rwx-segments", f"{W}/c.S", f"{H}/bones.c", f"{W}/d.c", "-o", f"{W}/b.elf"], check=True)
subprocess.run([G[:-3] + "objcopy", "-O", "binary", f"{W}/b.elf", f"{W}/b.bin"], check=True); b = open(f"{W}/b.bin", "rb").read(); b += b"\0" * (-len(b) % 4); m = [0] * 1024 + list(struct.unpack(f"<{len(b) // 4}I", b)); m += [0] * (8192 - len(m)); open(f"{W}/m.hex", "w").write("\n".join("%08x" % x for x in m))
sy = {l.split()[2]: int(l.split()[0], 16) for l in subprocess.run([G[:-3] + "nm", f"{W}/b.elf"], capture_output=True, text=True).stdout.splitlines()}; sz = subprocess.run([G[:-3] + "size", f"{W}/b.elf"], capture_output=True, text=True).stdout.split()[6]
open(f"{W}/tb.v", "w").write(TB); subprocess.run(["iverilog", "-g2012", f"-DL={L}", "-o", f"{W}/t.vvp", f"{W}/tb.v", f"{H}/rv_pipe.sv"], check=True); o = subprocess.run(["vvp", "t.vvp"], cwd=W, capture_output=True, text=True, timeout=300).stdout.split(); cy, ins, fi = map(int, o[:3])
g = [int(x, 16) if "x" not in x else 0 for x in open(f"{W}/mem.txt")]; at = sy["OUT"] // 4; t = 5000 / 16384; P = []; er = ep = 0
for i in range(N):
    p, q = [[x / 16384 for x in K[j][i]] for j in (0, 1)]; s = -1 if sum(x * y for x, y in zip(p, q)) < 0 else 1; r = nrm([x * (1 - t) + s * y * t for x, y in zip(p, q)]); v = [x / 256 for x in B[i][:3]]
    if B[i][3] >= 0: Q, V = P[B[i][3]]; R = mat(Q); v = [V[k] + sum(R[k][j] * v[j] for j in range(3)) for k in range(3)]; r = mul(Q, r)
    P.append((r, v)); R = mat(r); f = struct.unpack("<12f", struct.pack("<12I", *g[at + 12 * i:at + 12 * i + 12])); er = max(er, *(abs(f[4 * k + j] - R[k][j]) for k in range(3) for j in range(3))); ep = max(ep, *(abs(f[4 * k + 3] - v[k]) for k in range(3)))
print(f"memory {L} cycles: {cy} cycles, {ins} instructions ({cy / ins:.2f} each), {cy / N:.0f} cycles a bone, {fi} lines read ({fi / N:.1f} a bone), program {sy["K0"] - 0x1000 if sy["K0"] > sy["main"] else 0} bytes; largest error: rotation {er:.5f}, place {ep:.5f}")
