# Speeding up the PR #9 host build (branch `speed`, on top of `lut-reduce`)

> **記録**: これは 2026-12-21 から 24 の時点の作業記録で、今の回路とは違います。今の構成は [architecture.md](architecture.md) を参照してください。


> **All clock frequencies (Fmax) in this file up to §22 are too high and must not be used** (found 2026-12-23, §23): nextpnr 0.11.1 has no
> timing for LUT1, LUT2 and LUT3, so it left out every path through them. The build of §22 (+ §23) reaches 47.95 MHz, not 126; §24 brings it to 65.12 MHz with a corrected
> tool, which Gowin's own tool then put at 49.96 MHz; **§25 has the figures that count** (63.12 MHz, no violation). Cycle
> counts, LUT / BSRAM counts and the pixel checks are not affected; times in ms hold only if the clock is reached.

Starting point: PR #9 (lut-reduce, 89a2a49): WARPS=3, T=4, FP_LANES=2, regfile rs ports
in BSRAM, SPI host bus, compute data memory in SDRAM (dmem_sd), vertex kernel.
Placed at 14,081 LUT4 (67.9%).

## Where the time goes (measured, before)

| workload | cycles | notes |
|----------|--------|-------|
| scene/tex (5 tris) | 120,967 | 0 mismatches |
| many: NTRI=400 SIZE=6 BHB=3 | bin 22.7k, render 476,004 (~1,190/tri) | SDRAM client 1: 12,369 requests, 296,856 words, ~395k cycles = the per-band flat scan |
| vertex kernel N=500 THREADS=252 | 80,448 (~160/vertex) | 0 mismatches |

MMD model1052 (5,036 vertices, 4,784 faces), estimated per frame:

| part | time |
|------|------|
| SPI triangle setup: 21 REG frames + STATUS polls per triangle, ~280 us | **~1.3 s (dominant)** |
| band flat scan: every band rereads every triangle record (3 bursts each) | ~4.7M cycles, ~75 ms |
| vertex transform on the GPU | ~13 ms |

## 1. Y table: each band reads only the records of triangles that overlap it

band_ctl.sv. At submit, the triangle's y range {y1, y0} (2 x CB bits) is collected into an
8-entry buffer and written to SDRAM as one 8-word burst per 8 triangles at `a_base`
(host register 31, which run_raster already sends as `1f e0000`). `cmd_render` flushes a
partial burst first. In render, R_BAND loads the y burst for `cur_tri` (1 burst per 8
triangles), skips triangles whose range misses the band in 1 cycle, and fetches the
record (3 or 4 words) only on a hit. The record capture of by0/by1 is gone. The y-burst
buffer is shared between the write and read sides (one write port) to save LUT.

| workload | before | after |
|----------|--------|-------|
| many400 render | 476,004 | **123,753 (3.85x)** |
| scene/tex | 115,999 | 118,276 (+2%, extra y bursts on 5 tris) |
| persp total | 187,138 | 188,490 |

All 0 mismatches. LUT est +210..300 (13,649 -> 13,859), and placement **failed** at
14,287 (68.9%) and 14,387 (69.4%). So it needs LUT back from somewhere: step 2.

## 2. ATTR=0: no hardware attribute interpolation, triangle constants in a constant memory

`-G ATTR=0` (default stays ATTR=1 for the existing host flow):

- band_ctl / raster keep only the edge setup (3 correction words instead of 6); the z/u/v
  planes are not interpolated in hardware.
- Host register 12 (CDATA) writes triangle constants to `cmem` (128 x 32 BSRAM, 8 slots
  x 16 words). The launcher preloads R1 = slot base, then {R3 = y, R2 = x}.
- New `LDC rd, rs, #k` (GROUP0 sub 9): 16-bit half `k&1` of constant word `rs + k>>1`.
  The shader computes z/u/v as plane equations (FP32-18): `c0 + c1*x + c2*y`
  (6 LDC + 2 FMUL + 2 FADD + FCVT per value).
- run_raster.py `GEN=1` writes the constants (z scale 65535 offset -32768, u/v scale 256)
  and uses the generated gtex/gfog shaders and an exact model.

This follows the plan to move shading-like work to general instructions.

| build | LUT4 packed | result |
|-------|-------------|--------|
| base (PR #9) | 14,081 (67.9%) | placed |
| + y table | 14,287 (68.9%) | **placement failed** |
| + y table + ATTR=0 | **13,506 (65.1%)** | placed, routed: clk_gpu 88.8 MHz, clk_pix 103.8 MHz (63 MHz target), packed |

many400 with GEN=1 (gtex shader): render 456k cycles, 0 mismatches. Now shader-bound
(~82 cycles per 2x2 quad with 3 warps), not memory-bound. scene/gtex (5 tris): 0 mismatches.

## 3. Optional FMA.32 (`-G FMA=1`)

`FMA.32 rd, rs, rt, #k` = FMUL opcode with ins[11]=1, k in ins[10:7]:
rd = rs * C[k] + rt where C[k] is the warp's triangle constant word (slot base + k).
A pipelined multiplier sits in front of each FP lane; the product enters the lane 2
cycles later as an FADD. FMUL becomes FMA with addend -0 (exact), so the lane's own
multiplier is removed (HASMUL=0). Two roundings, same as FMUL then FADD in the model.
A non-multiply FP op is held 3 cycles after a multiply.

| | ATTR=0 | ATTR=0 + FMA |
|-|--------|--------------|
| many400 gtex render | 456k | **310,876 (-32%)** |
| LUT est | 13,105 | 13,863 (+758) |

Not placed yet (est is close to the failing range). Off by default.

## Sims (all bit-exact)

- run_raster.py scene/tex, floor/persp, many400 with ATTR=1 (y table)
- GEN=1 scene/gtex, many400 gtex, ATTR=0
- GEN=1 FMA=1 many400
- syn/host/sim.sh (SPI, full board system) with ATTR=0: see below

## Reproduce

```
# gpu-level sims
cd sim/raster && NTRI=400 SIZE=6 BHB=3 python3 run_raster.py ...      # ATTR=1
GEN=1 ... python3 run_raster.py ...                                      # ATTR=0 shaders
GEN=1 FMA=1 ...                                                          # FMA
# board system over SPI
ATTR=0 syn/host/sim.sh OUT REFDIR
# synth + place
ATTR=0 FMA=0 syn/host/synth.sh ...
```

## 4. Triangle setup on the GPU (syn/host/run_setup.py)

Measured over SPI (PR #9 host build, ATTR=0, 400 triangles): sending the setup as 21 register
writes + status polls per triangle took **~14,000 cycles a triangle** (5.69M cycles for 400;
the frame came out identical). A GPU kernel now does the setup and writes the records and
the y table straight to SDRAM; the host only sets the count (CMD bit 4) and renders.

Hardware changes (all in the ATTR=0 build):

- **Vertex-form edges** (band_ctl.sv): a record holds {ya, xa} and {B, A} per edge; band_ctl
  computes the start value e = A (cx - xa) + B (cy - ya) - !topleft at the band start (one
  16x17 multiplier, 3 cycles an edge) and the steps A*16, B*16. So the kernel needs no 32-bit
  integer math. Same pixels as the host setup (checked: 0 edge/box differences on 400 tris).
- **x box in band_ctl** from the three vertices (min/max, floor, clip; an empty box is skipped).
- **16-word records** (RBASE + id*16): words 0..8 the z/u/v plane constants, 9..11 vertices,
  12..14 {B, A}, 15 {by1, by0} (host submit only). Render fetches 2 bursts instead of 4.
- **CMD bit 4**: next_id = data[31:16] (records written by a program; no y-burst flush).
- **LDR / STR rs, #k, @r**: 6-bit address offset (ins[10:5]) and 2-bit data region
  (ins[12:11]), 18-bit data addresses. dmem_sd has 4 regions (0 = the old split, 1..3 full 64K-word
  windows at base1..base3; CTRL A=4, 5 set base2, base3).
- **dmem_sd answers without the ACK cycle** (the next pick skips the channel being answered):
  vertex kernel 80,448 -> 78,432 cycles (0 mismatches).

The kernel (227 instructions, one thread per triangle, branchless): load the 3 vertices and
corner u/v, FP32 signed area (zero -> culled), swap two vertices for counter-clockwise edges,
y range with the host's rounding (culled -> {0, 0x3FF}, never in a band), planes from
FRCP(area) in subpixel units: per attribute dadx = da1*p1 - da2*p2, dady = da2*p3 - da1*p4,
a0 at pixel (0, 0) centre. A Python model mirrors every FP op (check.py / frcp_model.py).

| test (400 tris, THREADS=128) | result |
|------------------------------|--------|
| records + y table vs model | 0 word mismatches |
| frame vs model (gtex) | 0 pixel mismatches |
| kernel, 32-word records | 215,376 cycles (dmem: 23,604 accesses, 3,574 misses) |
| kernel, 16-word records, no ACK cycle | **182,352 cycles** (25,004 accesses for 512 padded tris, 2,549 misses) = ~356 cycles a triangle |
| render after it | 256,992 cycles |

So per triangle: SPI ~14,000 cycles -> GPU ~360 cycles (~40x). LUT est 13,605 (synthesis,
before the 16-word change).

Limits now: u, v are 8.8 in an int16 plane, so a texture coordinate must stay under 128
texels; vertex coordinates must stay within about +-1,000 px (16-bit differences).

## 5. One MMD frame: model1052 (5,036 vertices, 4,784 faces)

Vertices through run_vtx.py's bit-exact vertex model (one camera matrix), then the setup
kernel on the GPU (5 launches of 1,024, THREADS=128) and the band render (gtex, one 128x128
texture), all over SPI in syn/host/tb_host.v. Measured on the 32-word-record build (the
16-word one is ~20% faster in setup):

| phase | cycles | ms at 63 MHz |
|-------|--------|--------------|
| vertex transform (~156 cycles a vertex, measured on 500) | ~790k | ~12.5 |
| triangle setup on the GPU (incl. SPI control) | 2,166,432 | 34.4 |
| band render | 2,909,472 | 46.2 |
| **frame** | ~5.9M | **~93 (~10.7 fps)** |

Before: SPI setup alone ~1.3 s a frame. All 4,784 records bit-exact; the frame is 0 pixel
mismatches against the model (26,643 pixels drawn):

![model1052 frame](images/speed_mmd_frame.png)

## 6. Measurements, 2026-12-21 (all in one place)

### Board build of this branch (ATTR=0, SUBMIT=1, FMA=0, 16-word records)

| | value |
|-|-------|
| LUT4 (nextpnr, packed) | **14,012 / 20,736 (67.6%)** |
| ALU | 2,922 |
| BSRAM | 45 / 46 |
| clk_gpu | **84.91 MHz** (PASS at 63) |
| clk_pix | 104.10 MHz |
| bitstream | packed |

(PR #9 base: 14,081 placed; y table alone at ATTR=1: 14,287 failed.)

### Setup

| | cycles |
|-|--------|
| PR #9 host setup over SPI (21 REG frames + polls a triangle) | ~14,000 a triangle |
| GPU kernel, 32-word records | 538 a triangle (dmem 23,604 accesses, 3,574 misses / 400 tris) |
| GPU kernel, 16-word records, no ACK cycle | ~356 a triangle (dmem 25,004 accesses for 512 padded tris, 2,549 misses, busy 102,965 of 182,352) |

### Render of the MMD frame (model1052, gtex, gpu-level sim with stats, `SCENE=mmd STATS=1`)

| item | value |
|------|-------|
| render cycles | 2,786,850 |
| triangles drawn / triangle-band loads | 4,183 / 7,774 |
| 2x2 quads scanned (box) / shaded | 126,782 / 30,918 |
| shader instructions issued | 1,174,887 (38 a quad, 17 of them FP32) |
| texture: lookups / fills | 32,179 / 1,261 (3.9% miss), fills 50,440 SDRAM cycles |
| SDRAM y-table reads (every band rereads all 598 y bursts) | 16,213 requests, 258,885 cycles |
| SDRAM record traffic (fetch + host submit) | 11,957 requests, 282,785 cycles |
| SDRAM band write-out | 40,080 cycles |
| SDRAM busy, all kinds | 673,212 (24% of render) |

Shader time: 30,918 quads x 38 instructions x ~7 cycles / 3 warps = ~2.74M, about the whole
render. So the render is bound by **instruction latency in the warps**, not by memory: the
SDRAM is busy 24% of the time and mostly overlapped. The y-table scan (each band rereads
the whole table, serially) is the largest memory item, ~9%.

### Why ~7 cycles an instruction per warp

The core issues one instruction of a warp and waits until it is written back before the
next (no forwarding, no scoreboard; "with WARPS >= 4 the pipeline can issue every cycle").
With 3 warps:

- integer / LDC: ISSUE -> READ -> EXEC -> WB, ~4-5 cycles before the warp's next instruction
- FP32: through fp_exec, 4 threads on 2 lanes (2 passes) plus the alu32f pipeline, ~9-10 cycles;
  an FP instruction also blocks the other warps' FP issue for a cycle (lane contention)
- TEX: hit a few cycles, a fill ~40 SDRAM cycles (32 words)
- mix of 21 integer-like + 17 FP32 a quad -> ~7 on average (estimate from the pipeline; the
  per-stage split is not yet measured separately)

What would help: FMA (-6 FP instructions a quad, ~-30%, +760 LUT), LDC.32 (18 -> 9 LDC),
4 warps, or letting a warp issue its next independent instruction (a small scoreboard;
estimate +150-300 LUT, not tried).

Software only: `gtexc` keeps the 6 slope constants in registers while a warp stays on one
triangle: many400 render 455,275 -> 423,645 cycles (-7%), issued 210,675 -> 182,642; the
5-triangle scene 0 mismatches.

### BSRAM use of the board build (45 / 46, from syn/build/lutexp_k16/top.json)

One block = 18 Kbit (36-bit x 512 SDP, or 9/18-bit DP).

| user | blocks | holds | bits used per block | fill |
|------|--------|-------|---------------------|------|
| register files, rs port, all 12 lanes (3 warps x 4) | 12 | 16 pair entries x 32 bit a lane | 512 | **2.8%** |
| register files, rt port, warp 0 only (4 lanes) | 4 | same | 512 | **2.8%** |
| band colour buffer (4 banks x 2 x 9-bit) | 8 | 2 sets x 8 lines x 320 px x 16 bit | ~10 K | ~56% (256 columns per bank, 160 used) |
| band Z buffer | 8 | same | ~10 K | ~56% |
| texture cache data | 4 | 4096 x 16 bit | 16 K | 100% |
| FRCP table, one per FP lane | 2 | 128 x 10 bit (the same ROM twice) | 1.3 K | **7%** |
| SPI host write buffer, read buffer | 2 | 8 x 32 bit each | 256 | **1.4%** |
| data cache (dmem_sd) | 1 | 512 x 32 | 16 K | 89% |
| scan-out line buffer | 1 | 512 x 32 | 16 K | 89% |
| program memory (host-written) | 1 | 256 x 32 | 8 K | 44% |
| instruction cache | 1 | 256 lines | 8 K+ | ~50% |
| triangle constant memory | 1 | 128 x 32 | 4 K | 22% |

Waste and what could change:

1. **Register files (16 blocks at 2.8%)**: one block per lane per port. Only one warp is in
   the READ stage in a cycle, so lane l of all 3 warps could share one block (48 entries):
   rs 12 -> 4 blocks, and rt of all warps 4 blocks (warps 1-2 rt now in LUT RAM, 64
   RAM16SDP4 = ~512 LUT). Cost: different warps can write in the same cycle (ALU write-back
   vs a load / FP / TEX result), so writes need arbitration or a second write port. Frees
   ~8 BSRAM and ~500 LUT (room for FMA). Not tried.
2. **SPI buffers (2 blocks at 1.4%)** -> LUT RAM: +~128 LUT slots, -2 BSRAM.
3. **FRCP table twice (2 blocks at 7%)**: one dual-port ROM for both lanes, -1 BSRAM, ~0 LUT.
4. **Program memory + instruction cache** hold the same 256 instructions; on this build
   the program memory is already a 1-cycle BSRAM. (Kept: the icache stays as asked.)
5. Band buffers: banks are 256 columns deep for 160 used (62.5%); inherent to the bank
   addressing, not cheap to fix.

### Instruction latency and what other warps / a scoreboard can absorb (estimate)

Per instruction, counted from the RTL (issue to the warp's next issue):

- integer / LDC: 4 = issue, register read (BSRAM), execute, write-back
- FP32: 8 = issue, register read, hand-over to fp_exec, input register (IREG), 2 passes
  (4 threads on 2 lanes), split stage (FPIPE = 2), done / write-back
- the FP unit itself takes a new FP op (from another warp) every 2 cycles

Static analysis of the programs (syn/dep_estimate.py): one warp's time for the loop body,
in order; with a scoreboard (the next instruction issues as soon as its sources are
ready, still in order); with the body rescheduled; then 3 warps = max(one warp / 3,
instructions (1 issue a cycle), 2 x FP ops (FP unit)). "fast" = int 3, FP 6 cycles.

| program (unit) | instr / FP | today | + scoreboard | + scoreboard + schedule | fast + scoreboard + schedule |
|----------------|------------|-------|--------------|-------------------------|------------------------------|
| gtex shader (2x2) | 38 / 17 | 75 (measured ~76-82) | 44 | 40 | 38 (issue-bound) |
| gtex + FMA (2x2) | 20 / 11 | 43 | 33 | 30 | 23 |
| vertex kernel (4 vertices) | 135 / 34 | 381 | 191 | 186 | 160 |
| setup kernel (4 triangles) | 223 / 62 | 507 | 268 | 254 | 223 |

The shader is latency-bound: 3 warps hide only a third of one warp's 226 cycles, so a
scoreboard cuts it by ~40%. The vertex and setup kernels are bound by the data memory
instead (one access at a time: vertex ~48 memory instructions x 4 lanes x ~3.5 cycles =
~670 cycles per 4 vertices, measured ~620; setup ~1,420 per 4 triangles with misses), so
for them a faster data memory comes first.

Cheaper scoreboard (one integer instruction plus one FP / memory / TEX op in flight per
warp): gtex 75 -> 71 (60 rescheduled), FMA 39 / 35, vertex 381 -> 317, setup 507 -> 467.
The shader's chains (LDC -> FMUL -> FADD -> FADD -> FCVT) leave little to overlap unless
integer instructions also issue back to back, so the full scoreboard is the one that pays;
it lets a warp's integer and FP results land in the same cycle, which a split register file
(FP / integer) would take without arbitration.

FP / integer register file split, counted on the code (syn/dep_estimate.py): operands
read from the other file: gtex 18 (all FP constants from LDC), vertex 62 (matrix and
position loads), setup 27 (18 stores of FP results, 6 FP constants, 3 integer tests of the
area's sign / zero). With FCVT converting between the files and LDR / LDC / CONST / STR
able to name either file, only those 3 setup instructions would need a move.

Measured so far: FP 8 -> 6 cycles (FP_IREG=0, FP_FPIPE=1): vertex kernel 78,432 -> 74,832
(-4.6%, 0 mismatches). Each change alone costs ~0 LUT (est 13,579 / 13,575), both together
est 14,672 (+1,087, not understood yet).

### SDRAM latency (simulation: SDRAM clocked with the GPU; on the board it runs at 120 MHz
against 63, so about half these in GPU cycles)

| access | cycles (controller ACTIVE to idle) |
|--------|------------------------------------|
| one 8-word burst (y table) | ~16 (eff 0.50 words a cycle) |
| 16 words (record fetch) | ~24 (0.68) |
| 32 words (texture tile fill) | ~40 (0.80) |
| 8-word line write-out bursts of a band | eff 0.96 |
| dmem_sd hit | 3 (store) / 4 (load) cycles; a miss adds one burst fill (+ one write-back if dirty) |

### Shared BSRAM + DMA (estimate)

BSRAM is 45/46 used. A DMA could remove only the misses: in the 400-triangle setup at
most ~70k of 215k cycles (~30% of setup, ~41 -> 28 ms for MMD), for +200-300 LUT and 2-4
BSRAM. Cheaper first: 16-word records (done: 538 -> 356 cycles a triangle), 32-bit stores,
no-fill for overwritten lines.

## 7. Instruction encoding today, and the planned FP-file split

### Today (32-bit instructions, sim/asm.py)

| Field | Bits | Notes |
|---|---|---|
| op | 31:28 | all 16 opcodes used (0 group, BR, CMP, ADD, SUB, MUL, DIV, LDR, STR, CONST, FADD, FSUB, FMUL, FCMP, FCVT, RET) |
| rd / rs / rt | 27:23 / 22:18 / 17:13 | 5 bits each, R29..R31 are ids |
| BR | nzp 27:25, target 7:0 | |
| CONST | imm16 15:0 | bits 22:16 unused |
| ADD / SUB / MUL / DIV / CMP | 12:0 unused | |
| LDR / STR | region 12:11, offset #k 10:5 | bits 4:0 unused |
| FP ops | .32 (FP32-18 pair) 12, FCVT kind / FRCP 11:10, FMA 11 + constant k 10:7 | FCVT kind 0 int16->float, 1 float->int16, 2 the other format, 3 FRCP |
| 0 group | sub-op 11:8 (1 TEX, 2 EMIT, 3 AND, 4 OR, 5 SHL, 6 SHR, 7 CSCALE, 8 MULHU, 9 LDC, 10 MIN, 11 MAX) | EMIT.R 12; LDC word k 17:14, high half 13, bit 12 unused; 12 SHADE (section 41); sub-ops 13..15 free |

New instructions go into the 0 group or into unused bits of existing ones.

### Planned split (FPRF=1; FPRF=0 keeps today's ISA)

- F0..F31: 32-bit registers (FP32-18 as today's pairs hold it), a file of their own. Every `.32` FP op reads and writes only F. FP16 ops stay on the 16-bit file.
- FCVT.32 crosses files, so a conversion is also the move: kind 0 int16 -> FP32 (rs int, rd F), kind 1 FP32 -> int16 (rs F, rd int), kind 3 FRCP.32 (F -> F). Kind 2 with .32: FP32 -> FP16 (rs F, rd int); without .32: FP16 -> FP32 (rs int, rd F).
- LDR / STR bit 4 = data register in F, bit 3 = .32 (words k, k+1). The address register is always in the int file.
- LDC bit 12 = LDC.F: the 32-bit constant word into an F register.
- CONST bit 22 = CONST.F: F = imm16 << 16 (sign, exponent and the top mantissa bits: enough for 0.5, 1.0, 256 ...).
- Physical: per lane one BSRAM pair for the int file (rs, rt copies) and one for F, shared by the 3 warps (rows {warp, reg}); 16 blocks as today. Separate files also split the write traffic (FP results to F, int / TEX / LDR to int).

### Fast FP (FP_IREG=0, FP_FPIPE=1: FP32 8 -> 6 cycles)

- many400 gtex render 479,304 -> 423,931 cycles (-11.6%), vertex 78,432 -> 74,832 (-4.6%), 0 mismatches.
- The +1,087 LUT synth estimate for both together is the FRCP table: with no register in front of it, the 2 SPX9 block ROMs become LUTs. Needs a registered table read before this is worth placing.

## 8. Scoreboard (`-G SB=1`) and the quick core test

### Quick core test (sim/quick/run_quick.py, about 25 seconds)

The band build's core alone (sim/quick/quick_top.sv: 3 warps, icache, 2 FP lanes, TEXC, shared
LSUs, 18-bit data addresses) runs small real kernels with simple models (sim/quick/tb_quick.v):
data memory one access at a time (LAT + 0..JIT cycles), TEX through a 3-deep queue (TLAT + 0..JIT),
constants from a BSRAM-like memory. Each test runs on the new build and on a reference build
(default SB=0 FP_IREG=1 FP_FPIPE=2) and must give the same written words / emitted pixels.

```
python3 sim/quick/run_quick.py SB=1                # all four tests, vs today's core
SB=1 JIT=9 python3 sim/quick/run_quick.py          # more random memory / TEX latency
FP_IREG=0 TESTS="gtexc gtex" python3 sim/quick/run_quick.py
REF_SB=1 SB=1 FP_IREG=0 python3 sim/quick/run_quick.py   # change the reference too
```

Tests: vtx (run_vtx.py kernel, 96 vertices), setup (run_setup.py kernel, 48 triangles),
gtexc / gtex (96 quads over 8 triangles). Cycle counts are relative (the memory model is a
cache that always hits); whole-scene runs (run_raster.py, run_setup.py, run_vtx.py) stay
for milestones.

Workflow: synth estimate (syn/host/synth.sh, 4-5 min here) or nextpnr's packed LUT4 (printed
right after packing, before placement), then the quick test, then whole scenes.
The yosys "packed est" moves by several hundred LUT between near-identical builds, so small
differences need the nextpnr number.

### Scoreboard

A warp keeps issuing while its earlier instructions are in flight (in order). Per warp:
a busy bit per register (set at issue, cleared by the write), compare-in-flight, branch
(blocks issue until WB), one memory op and one TEX at a time, and a register-file write-port
reservation (WB 3 cycles after issue, FP results L_FP cycles after); a TEX result that finds the
port taken waits in a holding register, a load waits in the LSUs. PC advances at issue.

| Test | SB=0 | SB=1 |
|---|---|---|
| many400 gtexc, whole scene | 447,674 | 384,582 (-14.1%), 0 mismatches |
| vertex N=500, board system | 78,432 | 72,096 (-8.1%), 0 mismatches |
| quick gtexc / gtex | 8,510 / 7,988 | 6,990 / 6,692 (-17.9% / -16.2%) |
| quick vtx / setup | 32,866 / 17,676 | 32,168 / 17,346 (-2.1% / -1.9%) |

Cost: nextpnr packed LUT4 15,812 vs 14,012 (+1,800, 76%). Removing parts one at a time
(register compares, TEX holding register, port reservation) did not lower the yosys estimate,
so the cost is spread out; cheaper variants to try: unit-level busy bits, or barrier numbers
in the instruction (Maxwell-style) with a few counters per warp.
The board-system setup run with SB=1 has not finished yet (the quick setup test passes).

### FP 7 cycles (FP_IREG=0, FP_FPIPE=2)

Packed LUT4 14,006 (same as today). Vertex 78,432 -> 75,120 (-4.2%), quick gtexc / gtex -4.5% / -4.8%.
FP 6 cycles (FP_IREG=0 and FP_FPIPE=1) was dropped: +958 LUT in synthesis (LUT1 + MUX2_LUT5, not
the DSPs), even with the FRCP table kept in BSRAM (src/frcp_tab.sv, read a cycle early from READ).

## 9. FP register file split (`-G FPRF=1`, with FP16=0) and SB=2

### What changed

- **Registers:** R0..R31 (16-bit, R29..R31 ids) and F0..F31 (32-bit FP32-18), each a file shared by
  the 3 warps: per lane two BSRAM copies (read ports) with rows {warp, register}
  (src/rf_shared.sv). 16 blocks as before (BSRAM 45/46); the per-warp write-source muxes and the
  LUT-RAM read ports of warps 1, 2 are gone (RAM16SDP4 140 -> 76).
- **Write ports (one per file):** WB and FP-unit results take their cycle at issue (rsv_i / rsv_f);
  a TEX answer waits in the cache (tex_cache `r_ready`), a load in the LSUs, the raster preload
  in the launcher (`preload_ok`).
- **ISA:** every FP instruction is FP32-18 and uses F registers; FCVT crosses files (kind 0
  int16 -> F, kind 1 F -> int16, kind 2 F's high half -> int16, exact; kind 3 FRCP F -> F);
  LDC.F (32-bit constant word), CONST.F (F = imm << 16), LDR.F / STR.F (two data words, k and k+1).
  sim/asm.py takes F registers and the .F forms.
- **SB=2:** the warp keeps issuing; the hardware keeps an FP-in-flight count, the pending load and
  TEX, and checks integer results against READ / EXEC / WB. Each instruction carries a 4-bit wait
  field in bits it does not use (sim/sbann.py fills it after assembly; 0 = wait for everything,
  so unannotated programs are safe).

### Numbers (3 warps, FP_IREG=0)

| Build | nextpnr packed LUT4 |
|---|---|
| FP16=0 | 13,666 |
| FP16=0 + SB=2 | 14,157 |
| FPRF=1 | 12,835 |
| FPRF=1 + SB=2 | 13,519 (placed: GPU 56.1 MHz, fails 63; critical path issue select via the SB=2 interlock) |

Quick core test (sim/quick, vs today's core with the old programs; outputs identical):

| Kernel | Instructions | FPRF=1 | FPRF=1 + SB=2 |
|---|---|---|---|
| gtex -> gtexf | 38 -> 29 | -14.7% | -39.8% |
| vertex (run_vtx.py kernel_f) | 154 -> 81 | -17.1% | -18.0% |
| setup (run_setup.py kernel_f) | 227 -> 217 | -3.3% | -6.0% |

The quick memory model serves one lane at a time, so vertex / setup gains are lower bounds.
Run: `FPRF=1 FP16=0 SB=2 TESTS="gtexf vtxf setupf" python3 sim/quick/run_quick.py`.

Whole systems (FPRF=1 SB=2 FP16=0 FP_IREG=0, 0 mismatches): vertex N=500 78,432 -> 61,584 (-21.5%),
setup 400 triangles 182,352 -> 166,512 (-8.7%), render many400 gtex 479,304 -> gtexf 313,381 (-34.6%).
Whole systems: `FPRF=1 SB=2 FP16=0 FP_IREG=0` with run_setup.py (SHADER=gtexf), run_vtx.py, run_raster.py (SHADER=gtexf).

## Next (state on 2026-12-21, end of session)

### Today's numbers

| Build | nextpnr packed LUT4 | GPU clock (placed) | Notes |
|---|---|---|---|
| this branch before today (k16) | 14,012 (67.6%) | 84.9 MHz | |
| FP 7 cycles (FP_IREG=0, FP_FPIPE=2) | 14,006 | 66.8 MHz (PASS at 63) | vertex -4.2%, quick shaders -4.5..-4.8% |
| scoreboard (SB=1) | 15,812 (76%) | not placed (stopped) | shaders -14..-18%, vertex -8.1% |
| SB=1 minus register compares (SBX=1) | 16,136 | - | LUT experiments: none of the parts alone |
| SB=1 minus TEX holding register (SBX=2) | 16,457 | - | is the cost; the yosys estimate and the |
| SB=1 minus port reservation (SBX=4) | 16,073 | - | packed count move by hundreds anyway |

- Place and route of the board build, run alone: placement (HeAP) 193 s plus annealing, routing 181 s.
  With several runs at once each takes about twice as long.
- `yowasp-nextpnr-himbaechel-gowin ... --pack-only` gives the packed LUT4 in about a minute;
  the yosys "packed est" moves by several hundred LUT between near-identical builds.
- Working order: synth (4-5 min) -> packed LUT4 (pack-only) -> quick core test (sim/quick, ~25 s)
  -> whole scenes and placement at milestones.
- Not finished: the board-system setup run with SB=1 (run_setup.py SB=1) did not finish in
  14 minutes once (a hang or just slow; the quick setup test passes). Run it again before
  turning SB on.

### Ideas, roughly in order of payoff

1. **Shader register allocation for the scoreboard.** gtex / gtexc reuse R6..R13 for all three
   planes, so even with SB=1 the planes cannot overlap (WAW / RAW on the same registers). Give
   each plane its own temporaries and interleave the planes; measure with
   `SB=1 TESTS="gtexc gtex" sim/quick/run_quick.py` (and SB=0 as reference).
2. **A cheaper scoreboard.** SB=1 costs +1,800 LUT. Options: busy bits per unit (FP in flight,
   load / store waiting, TEX waiting) instead of per register (cheap, but serializes
   independent FP ops); or barrier numbers in the instruction (Maxwell-style): the assembler
   marks "signals barrier k" / "waits for barriers m", the hardware keeps a few counters per
   warp. Needs instruction bits (see section 7: ADD-type ops have 12:0 free, FP ops few).
3. **FP register file split** (section 7): F0..F31 32-bit, LDR / STR .32, FCVT crossing files,
   LDC.F, CONST.F. More registers for the scoreboard to overlap, half the loads in vertex /
   setup, separate write ports for FP and integer results.
4. **Drop FP16** (only FP32-18 is used by today's shaders): removes the format muxes in
   fp_exec / alu32f and the FP16 cases of FCVT. Measure the packed LUT4 first.
5. **32-bit integer ops**: would remove FCVT round trips and pairs for addresses, but doubles
   the integer datapath and register width; estimate with the split (3.) in mind.
6. **Non-blocking LSU** (several data-memory requests in flight) for vertex / setup, which
   wait on data memory most of the time; 32-bit STR halves the setup stores.
7. **FMA** (-32% shader cycles, +758 LUT) once LUT is freed.
8. Render: the per-band y-table reread (~9% of the MMD render).

## 10. 63 MHz, program in SDRAM, 10-bit PC (2026-12-21, second session)

Board build: `ATTR=0 FMA=0 SUBMIT=1 FP_IREG=0 FP_FPIPE=2 SB=2 FP16=0 FPRF=1` (syn/host/synth.sh), placed at 63 MHz
with syn/host/tangnano20k_hdmi_spi.cst. One placement per build.

| Build | Change | packed LUT4 | BSRAM | clk_gpu (routed) |
|---|---|---|---|---|
| brd9 | section 9 as it was | 13,419 | 45 | 53.78 MHz **FAIL** |
| brd10 | SB=2 issue path cut (below) | 13,734 | 45 | 68.26 MHz |
| brd11 | program in SDRAM (ICFILL) | 13,249 | 44 | 69.05 MHz |
| brd12 | 10-bit PC | 13,419 | 44 | **69.14 MHz** |

### SB=2 timing (brd10)

brd9's critical path (18.6 ns): the READ / EXEC instructions' decode (w_int / wb_f / CMP of s1_ins, s2_ins) ->
hazard compare -> sb_ok -> issue arbitration -> next_target (pc + 1) -> icache deliver compare -> ibuf CE.
- s1_hw / s1_hf / s1_cmp (and s2_*) are decoded at issue from ibuf (per warp, then muxed) and carried along.
- `tgt_eq` (icache deliver) compares against s3_next_pc, pc + 1 and pc first; the late issue decision only
  picks one of the compares.
Same logic, same cycles.

### Program in SDRAM (ICFILL=1, brd11)

- The 256 x 32 program BSRAM and SPI PROG (06) are gone. The host writes the program with MEMWR bursts and
  sets CTRL A = 6 (pbase, 1024-word aligned, after reset 0x1BFC00) while the GPU is held in reset.
- core_pipe_wide ICFILL: a miss asks for the aligned line {pc[9:3], 000}; ready pulses 8 times in order, each
  word goes into its icache line, the missed word is delivered on its beat, the refill ends on the 8th.
- band_host_system: sd_arb N = 5, client 4 = refills (one 8-word burst at {pbase, line, 000}), rd_valid is the
  core's ready, m_rdata its data.
- Quick test: ICFILL=1 (tb_quick ICF: 8-word bursts after PLAT = 10 cycles). Cold misses cost +0.2..1.9%.

### 10-bit PC (brd12)

- PC width = PROGRAM_MEM_ADDR_BITS (board build 10). BR stays absolute: target {ins[13:12], ins[7:0]}
  (bits 24:12 of BR were free; the SB=2 wait field is 11:8). 8-bit-PC programs are unchanged.
- raster ENTRY and the warps' reset PC are 10 bits; the icache tag grows (256 lines: 2 tag bits).
- sim/asm.py encodes target bits 9:8 in [13:12]; run_setup.py allows 1024 instructions; tb_host / tb_quick
  hold 1024-word programs. Quick test builds with a 10-bit PC.

### Checks (current code)

| Test | Result |
|---|---|
| quick gtexf / vtxf / setupf (ICFILL=1, 10-bit PC) | 4,896 / 26,936 / 16,652 cycles: -38.7% / -18.0% / -5.8% vs the reference, outputs identical |
| board system, vertex N=500 THREADS=252 | 61,296 cycles (78,432 before section 9), 0 mismatches |
| board system, setup + render 400 triangles (SHADER=gtexf) | render 291,120 cycles vs 456,576 for the reference config (SB=0, FPRF=0, gtex) on the same code: **-36.2%**; records and pixels 0 mismatches |
| board system, MMD frame (model1052, brd9 code: the later changes keep the logic) | setup 1,573,008 (32-word-record build: 2,166,432), render 1,957,344 (2,909,472); records 4,784 / pixels 0 mismatches |

MMD frame at 63 MHz: vertex ~0.62M (estimated from N=500) + setup 1.57M + render 1.96M cycles = ~4.15M, **~66 ms
(~15 fps)**, was ~93 ms.

sim/quick/run_quick.py fix: the reference build's programs were generated with the build variables still set,
so with FPRF=1 the reference got the F kernels (vtxf timed out, setupf mismatched). gen_env() drops them.

## 11. Data memory: answer and pick in one cycle (dmem_sd FAST=1, 2026-12-22)

dmem_sd served one request per S_IDLE -> S_LOOK (-> S_RD) round: the setup kernel (about 62 data-memory
accesses a triangle) kept it busy 60% of the time. With FAST=1 the cycle that answers a store hit
(S_LOOK) or a read no other channel shares (S_RD) also picks the next request, so back-to-back hits
skip S_IDLE. A read shared by several channels still goes through S_IDLE (excluding its sharers from
the pick cost about +300 LUT for nothing measurable).

| Build | Packed LUT4 | Setup 400 tris | Vertex N=500 |
|---|---|---|---|
| brd12 (before) | 13,419 | 165,504 | 61,296 |
| brd15: store hits only | 13,434 (+15) | 158,592 (-4.2%) | - |
| brd14: every hit, sharers excluded | 13,731 (+312) | 147,936 (-10.6%) | - |
| **brd16: store hits + lone reads** | **13,485 (+66)** | **147,936 (-10.6%)** | **57,552 (-6.1%)** |

Checks (brd16 code, Verilator): setup + render 400 tris records / pixels 0 mismatches (RESULT 1,160,187);
vertex N=500 0 mismatches; MMD frame setup 1,396,752 (-11.2% from 1,573,008), render 1,957,488, records
4,784 / pixels 0 mismatches. MMD frame at 63 MHz: ~0.58M + 1.40M + 1.96M = ~3.94M cycles, **~62.5 ms**.

### Setup kernel by hand (kernel_f) and the record stream (NOFILL=1)

Misses by region (sim-only counters, 400 tris, brd16 code): record stores 1,294 (2 lines a record:
800 at best), triangle-list loads 748 (~225 at best), vertex loads 316; SDRAM fill + write-back
cycles 64k of the setup's 148k. The kernel touched each line twice, far apart: record words 18..29
first and the planes (0..17) last, vertex indices first and u / v (same triangle-list line) and the
vertex depths late, so 12 threads' lines (64-line direct-mapped cache) evicted each other in between.
run_setup.py kernel_f is now written by hand (kernel_f_auto keeps the old translation): every load at
the top (R10..R18 hold the depths and u / v: with FPRF they are free), the three planes in F26..F31
and F4 / F22 / F24, every record store at the end in order (words 0..29). Bit-exact (records identical).
With that order each record line's first store is word 0, so dmem_sd NOFILL=1 takes a region-2 line
on a store miss to word 0 without reading SDRAM (a line evicted half written is read back on its
next, non-word-0, store miss).

| 400 tris (board system) | Setup cycles | Misses (rec. stores / tri list / vertex) | Fill + WB cycles |
|---|---|---|---|
| brd16 code | 147,936 | 1,294 / 748 / 316 | 39,358 + 24,813 |
| + kernel_f by hand | 143,472 (-3.0%) | 1,024 / 344 / 256 | 27,508 + 20,029 |
| + NOFILL=1 (brd17) | **138,576 (-3.4%)** | 1,045 / 369 / 256 | 23,966 + 20,381 |

MMD frame (brd17 code): setup **1,243,392** (1,573,008 at the start of the day: -21%), render
1,957,632, records 4,784 / pixels 0 mismatches. Frame at 63 MHz: ~0.58M + 1.24M + 1.96M = ~3.78M cycles,
**~60 ms**. quick setupf: 17,926 (+1.2% vs the reference: its fixed-latency memory has no misses, so
only the longer load runs show), outputs identical.

Placement at 63 MHz (syn/host/tangnano20k_hdmi_spi.cst): brd16 13,485 LUT4, clk_gpu 75.96 MHz; **brd17
13,868 LUT4, 44 BSRAM, clk_gpu 70.73 MHz** (bitstream syn/build/lutexp_brd17/tiny_gpu.fs).

Packed LUT4 noise: brd17 (NOFILL=1) 13,868, the same code with NOFILL=0 13,033, brd16 (no NOFILL code)
13,485. The no-fill branch is a few LUTs; synthesis moves the packed count by +-450 between near-identical
netlists, so one packed number per change is not a reliable cost (the earlier "+438" for no-fill was
the same noise).

## 12. Freeing BSRAM for a shared memory (2026-12-22)

| Change | BSRAM | Cost |
|---|---|---|
| SPI host buffers: wbuf + rbuf (8 x 32 bits each, one BSRAM each) -> one hbuf (MEMWR and MEMRD never overlap) | 44 -> 43 | write-side 32-bit mux |
| Z single-buffered (raster / band_ctl ZS=1): only the drawn band needs Z, the write-out reads colour only; Z is cleared (640 cycles, visible columns) before each band (R_ZW), colour keeps its two sets | 43 -> 39 | render many400 313,381 -> 321,650 (+2.6%), MMD render 1,957,632 -> 1,959,216 (+0.08%) |

Colour cannot shrink the same way: 1,280 entries a bank (2 sets x 4 line pairs x 160) do not fit one
1K x 18 BSRAM. Checks: run_raster many400, board setup + render 400 tris and the MMD frame, records /
pixels / RDBUF 0 mismatches. brd19 (both): 13,642 packed LUT4, 39 BSRAM (7 free).

## 13. Shared memory + DMA for the setup records (dmem_sd SM = 1, 2026-12-22)

Region 2 is no longer cached: it is a 4K-word shared memory (4 BSRAMs, two 16-bit halves, port a for
the gpu through dmem_sd's state machine, port b for a DMA on its own sd_arb client, the last one) of
128 slots of 32 words, a ring over the triangles of one kernel:
- the DMA fills slot j % 128 with triangle-list entry j (16 words, one burst, SDRAM base1 + 8 + 8 j),
  at most 128 ahead of the oldest record not written out, only while the kernel runs (inv .. flush);
- the kernel (run_setup.py kernel_f) reads the entry from its slot (a load from a slot not filled yet
  waits), stores the record into words 0..29 of the same slot and then word 31 = 1;
- the DMA polls word 31 of the oldest slot, writes the slot's 32 words to SDRAM base2 + 16 j (2 bursts),
  clears word 31; busy (status done) waits for every finished record.
The kernel takes triangles block by block (4 (b iters + it) + threadIdx, header words 2 and 3) so the
three blocks in flight stay within the ring. The triangle list is 16 words a triangle (9 used) and each
launch's block starts on a 2^14-word SDRAM boundary, like base2: the DMA's addresses are
{base[20:14], j, ...}, no adders (tb_host DBASE1 moved to 0x100000: the padded blocks reached the program
at 0xBF000). kernel() (the reference for sim/quick) reads the same 16-word entries and also writes word 31;
sim/quick preloads the slots (din2.hex, no DMA there).

| | Before (brd19 code) | SM + DMA |
|---|---|---|
| setup 400 tris | 138,576 | **86,304 (-37.7%)** |
| misses (400 tris) | 1,750 | 369 (vertices and the y table only) |
| MMD setup | 1,243,392 | **801,168 (-35.6%)** |
| MMD frame at 63 MHz | ~3.78M cycles, ~60 ms | ~0.58M + 0.80M + 1.96M = **~3.34M cycles, ~53 ms** |
| vertex N=500 | 57,552 | 57,840 |
| quick setupf | 17,926 | 18,459 (ref 18,024), PASS |

Records, pixels, RDBUF, vertices 0 mismatches (400 tris, 1,100 tris in 2 launches, MMD in 5 launches).
brd20 (base + offset adders in the DMA): 14,393 packed LUT4, 43 BSRAM, placed at 63 MHz with clk_gpu 63.02 MHz.
brd21 (aligned bases, no adders): 13,948 packed LUT4 (ALU 2,622 -> 2,590), 43 BSRAM, placed at 63 MHz:
clk_gpu 70.88 MHz, clk_pix 96.46 MHz.

## 14. FMA with FPRF, and synthesis without wide LUTs (2026-12-22)

FMA (section 3: `FMA.32 rd, rs, rt, #k` = rs * C[k] + rt) now also works with FPRF = 1. The fix was in
core_pipe_wide: the F file's write-port reservation (rsv_f, hz_port) counted every FP op at L_FP,
but a multiply writes at L_FPM (2 later). Before the fix: 54 wrong pixels with SB = 2, 737 with SB = 0.
gtexf with FMA (run_raster FMA=1): per plane `LDC.F a0`, then `FMA x, a0, #dx` and `FMA y, t, #dy`
(gen_attrs' FMA order). run_setup passes FMA to the model.

| | FMA = 0 | FMA = 1 |
|---|---|---|
| raster many400 gtexf (issued) | 321,650 (160,779) | **249,957 (94,251), -22%** |
| MMD render (board) | 1,958,928 | **1,561,200 (-20%)** |
| MMD setup | 801,168 | 804,768 (FMUL is 2 cycles longer) |
| vertex N=500 | 57,840 | 59,280 |
| quick vtxf / setupf / gtexf / gtexcf | | PASS (-17.7% / +3.4% / -29.7% / -28.4% vs ref) |

All 0 mismatches (MMD records and pixels, 400 tris, vertices).

Packed LUT4 with the default synth_gowin (wide LUTs): FMA = 1 gives 15,566 against 13,948. In fp_exec
alone FMA costs only +241 LUT2-4 and +110 ALU. Most of the jump is constant LUT1s (INIT 00/11) that
only feed MUX2_LUT5 inputs: 562 in brd21, 991 in brd22, plus LUT1 buffers between the mux levels.
A lean FP32 multiplier in place of the front alu32f was larger (alu32f with op = FMUL is already
pruned), so it was dropped. `SYNOPT=-nowidelut syn/host/synth.sh` maps the muxes into LUT4s instead:

| packed LUT4 | wide LUTs | -nowidelut |
|---|---|---|
| FMA = 0 (brd21 code) | 13,948 | **12,653** |
| FMA = 1 | 15,566 | **13,068** |

Placed at 63 MHz (nw1 = FMA = 1, -nowidelut): 13,068 LUT4, 3,194 ALU, 43 BSRAM, **clk_gpu 94.18 MHz,
clk_pix 223.71 MHz** (brd21 with wide LUTs: 70.88 / 96.46 MHz). The MUX2_LUT5..8 chains were both the
LUT waste and the slow paths. synth.sh now uses -nowidelut by default (`SYNOPT=` for the old mapping).

Board build now: ATTR=0 FMA=1 SUBMIT=1 FP_IREG=0 FP_FPIPE=2 SB=2 FP16=0 FPRF=1, SM + DMA, -nowidelut.
MMD frame at 63 MHz: vertices ~0.58M + setup 0.80M + render 1.56M = **~2.95M cycles, ~47 ms**
(section 11: ~3.78M, ~60 ms).

## 15. The vertex kernel on the shared memory too (2026-12-22)

run_vtx kernel_f now reads each vertex record (x, y, z, matrix address: 7 words) from its
shared-memory slot (j % 128) * 32, filled by the same DMA from region 1 word 16 + 16 j, and gives the
slot back right after the loads with word 31 = 2 (dmem_sd: release without writing out). Block b
takes vertices 4 (b iters + it) + threadIdx (header word 11 = 4 iters, word 12 = 12: output step).
The matrices moved to region 0 after the outputs (mat0); kernel() (sim/quick's reference) still
reads the records at vin and writes the same word-31 stores (vertex in R28: R22, R23 hold FP32).
dmem_sd: j is 13 bits now (8191 slots a kernel), and the DMA addresses use adders again
(base1 + 8 + 8 j, base2 + 16 j), so the bases need no alignment.

| vertex N=500 | before | shared memory |
|---|---|---|
| FMA = 0 | 57,840 | 54,096 (-6.5%) |
| FMA = 1 | 59,280 | **54,528 (-8.0%)** |
| load misses | 396 | 70 (matrices, header) |
| fill + write-back cycles | 8,400 + 2,038 | 2,995 + 1,945 |

0 mismatches (vertices; 400 tris and MMD setup unchanged: 86,592 / 804,768, records and pixels 0).
quick vtxf / setupf PASS. nw2 (FMA = 1, -nowidelut): 13,113 packed LUT4, 2,763 ALU, 43 BSRAM.
nw2 placed at 63 MHz: clk_gpu 78.55 MHz, clk_pix 151.65 MHz.

## 16. Vertex memory-path experiments, wide stores, a trace (sim only, 2026-12-22)

The vertex kernel was neither SDRAM- nor FP-bound: with one memory op in flight at a time
(SHLSU, mem_claim) each op held the port about 7.9 cycles. Steps, all 0 mismatches:

| change | vertex N=500 | 400 tris setup | MMD setup |
|---|---|---|---|
| §15 | 54,528 | 86,592 | 804,768 |
| LDR.F both words in one access (WRD) | 45,024 | | |
| EXEC asks the data memory directly (MEMQ) | 40,704 | | |
| dmem rr / wr combinational | 37,680 | | |
| (early issue on mem_free: removed, MMD record mismatches) | 39,120 | 78,960 | 735,504 |
| kernel loads matrix column c + 1 during column c (VLA = 1) | 36,240 | | |
| dmem ERD: read the BSRAM with the address being picked, loads answer in S_LOOK | 32,640 | 73,776 | 678,624 |
| STR.F both words in one access (wide stores) | 32,640 | **69,456** | **641,040** |

Vertex total: 54,528 -> 32,640 (-40%). WARPS = 4 gave only -2.8% more (rejected).

Bug found with the trace: kernels address slot j as (j % 128) * 32, so a load of j + 128 could
read slot j's old record before the DMA refilled it (MMD tri 3232, 64 words). The slot address
is now (j % 256) * 32 and dmem_sd compares 8 bits (A[12] = j bit 7) against out_p.

nw3 (all above except wide stores, -nowidelut) packs to 13,443 LUT4 (+330 over nw2), 43 BSRAM;
not placed.

Trace: `XPX="-P tb.TRACE=1"` on run_vtx.py / run_setup.py writes OUT/trace.txt (-P tb.TRC0 / TRC1
limit the cycles); `tools/trace2perfetto.py trace.txt out.json kernel.s` makes a Perfetto file
(warp states, each issued instruction with its source line, dmem / DMA FSMs, shared-memory
accesses, in_p / out_p / mem_claim counters). Vertex N=500 warp-cycles from it: mem_claim 29.5%,
fetch 21.3%, fp_wait 13.0%, mem_wait 12.3%, issue 10.3%, other warp issued 8.7%.

### 16a. Instruction prefetch (IPF = 1)

The trace showed every issue followed by exactly 2 fetch cycles (ibuf holds one instruction,
refilled after issue), so a warp issued at most every 3rd cycle. IPF fetches pc + 1 into nbuf
while ibuf waits (not past a branch or RET); at issue nbuf moves up, or a word arriving that
cycle stays in ibuf. Also fixed: an icache hit of one warp in the cycle a refill delivers
another warp's missed word got the refill's word (ic_word is shared): the hit is now dropped and
looked up again (also changed the quick reference's cycles slightly).

| | before | IPF |
|---|---|---|
| vertex N=500 | 32,640 | 31,920 (-2.2%; fetch warp-cycles 19,780 -> 2,458) |
| 400 tris setup | 69,456 | 66,288 (-4.6%) |
| MMD setup | 641,040 | 626,640 (-2.2%) |
| MMD render (MARK 100 -> 1) | 1,561,056 | 1,463,856 (-6.2%) |

0 mismatches; quick vtxf / setupf / gtexf / gtexcf PASS. nw4 (wide stores + IPF, -nowidelut)
packs to 13,797 LUT4 (+354 over nw3), 43 BSRAM; not placed. In the vertex kernel the freed
cycles mostly became memory and FP waits: one memory op at a time stays the limit there.

### 16b. Early memory issue again (MEMF = 1)

The early issue (the next memory op issues in the cycle the last one is done with) had given
MMD record mismatches; the cause was the shared-memory slot alias (j + 128 read slot j, fixed
in §16), which faster loads hit. Back in, 0 mismatches, quick PASS:
vertex 31,920 -> 29,904 (-6.3%), 400 tris 66,288 -> 65,136, MMD setup 626,640 -> 609,792.

### 16c. The shared LSU as a pipeline (sim and pack only)

One memory op at a time was the vertex kernel's limit. The one shared LSU (T lanes) is now three
stages, so memory ops of different warps overlap (still one a warp, in order):
P waits for the ports (address, store data), Q drives the ports and takes the answers, R holds
the results until the register file port is free. Issue lets two ops past it that have not
finished Q, so P always has room and READ / EXEC never stall. A load answered while R is still
taken is not accepted: its request stays up and is answered again. MEMF is gone (the count
covers it).

| | one op (16b) | state copied x 2 | x 3 | **pipeline P/Q/R** |
|---|---|---|---|---|
| vertex N=500 | 29,904 | 25,728 | 25,296 | **25,728 (-14.0%)** |
| 400 tris setup | 65,136 | 60,384 | 60,096 | **60,240 (-7.5%)** |
| MMD setup | 609,792 | 567,744 | 565,872 | **568,320 (-6.8%)** |
| packed LUT4 | 13,927 | 14,361 | - | **13,940** |
| packed DFF | 6,505 | 6,866 | - | **6,702** |

0 mismatches (vertices, records, pixels), quick PASS. The copied versions were not kept. Not
placed: the clock is not known yet.

### 16d. Memory ops of one warp overlap too (MPW = 1, sim and pack only)

The trace of 16c: a warp's consecutive loads / stores each waited 9 to 16 cycles for the one
before, with the dmem idle half the time. The pipeline keeps order, so a warp may now issue its
next memory op at once; the data register travels with the op (P / Q / R), and the core counts a
warp's pending loads. sbann's bit 2 = 0 waits until no load is pending (it now collects the
registers of all pending loads); pending stores hold nobody up (EXEC has read their registers).

| | 16c | MPW | + VIL |
|---|---|---|---|
| vertex N=500 | 25,728 | 24,720 (-3.9%) | **24,576** |
| 400 tris setup | 60,240 | **54,768 (-9.1%)** | |
| MMD setup | 568,320 | **528,432 (-7.0%)** | |

VIL = 1: the vertex kernel finishes w first and runs x, y, z side by side (-0.6%). VLA = 0 is
slower (26,304). 0 mismatches, quick PASS.

Vertex trace now (22,951 cycles): with the LSU full the dmem is busy (idle in 426 cycles only),
so those phases are bound by dmem throughput: 7,122 accesses (one a cycle at best; per-lane
addresses) and 4,354 cycles of line fills + write-backs (19%; most fills are store misses of the
output). The rest is FADD chains waiting for each other (8 cycles each).

Packed: 13,929 LUT4, 6,702 DFF (16c: 13,940 / 6,702).

Placement of the 16c build (lsupipe) at 63 MHz: clk_gpu 73.83 MHz, clk_pix 193.80 MHz. Critical path
(13.55 ns): the LSU request through dmem_sd's pick, the BSRAM address and the slot-ready compare (qv).

### 16e. Kernel warps drift apart (ISSP = 1)

The three warps ran in step (spread of the same instruction over the warps: 14 to 81 cycles
median, a loop pass is about 530), so all loaded together, then all computed together. Round-robin
issue hands each ready warp one instruction in turn. ISSP = 1 keeps issuing from the same warp
while it can, then takes the next: the spread grows to about 450 cycles, and cycles with every
warp waiting for memory / FP drop from 26.1% / 15.7% to 18.1% / 5.0%.

| | round robin | same warp first | kernels only (r_mode = 0) |
|---|---|---|---|
| vertex N=500 | 24,576 | 21,984 | **21,984 (-10.5%)** |
| 400 tris setup | 54,768 | 54,048 | **54,048 (-1.3%)** |
| MMD setup | 528,432 | 525,264 | **525,264 (-0.6%)** |
| MMD render (MARK 100 -> 1) | 1,463,856 | 1,498,848 (+2.4%) | **1,463,856** |

Fixed priority (lowest warp first) gave 21,696 / 54,624: not taken, the last warp can starve.
0 mismatches, quick PASS; packs to 13,974 LUT4 (+45 over 16d), 6,702 DFF.

Placement of the 16d build (mpw) at 63 MHz: clk_gpu 74.13 MHz, clk_pix 220.60 MHz; the same critical
path (dmem answer -> LSU -> dmem pick -> qv).

Placement of the 16e build (issr) at 63 MHz: clk_gpu 63.21 MHz (barely), clk_pix 246.73 MHz; still
dmem answer -> LSU -> dmem pick -> slot compare (qv). The compare now runs a cycle later on
registers (pa_ready), with the same cycles in every sim: 13,846 LUT4, 6,723 DFF (qvcut).

### 16f. Instruction scheduler (sim/sched.py)

The core issues a warp's instructions in order, and the setup kernel reused R0 / R25 for every
temporary, so results were waited for one after the other. sim/sched.py reorders each basic block
of an FPRF kernel and renames its registers (list scheduling on a simple latency model), before
sbann sets the wait fields. Loads pass loads; stores keep their order with accesses of their
region; blocks with TEX / EMIT (the shaders) are left alone. SCHED=0 turns it off.

| | written order | scheduled |
|---|---|---|
| vertex N=500 | 21,984 | **19,968 (-9.2%)** |
| 400 tris setup | 54,048 | **46,128 (-14.7%)** |
| MMD setup | 525,264 | **416,544 (-20.7%)** |

0 mismatches, quick PASS. The assumed latencies (FP, integer, load) are picked per kernel by
simulation: 6/4/20 vertex, 9/4/30 setup. The result is sensitive to them: setup with 6/4/20 takes
60,096 (400 tris) / 475,008 (MMD); why is not known. Others tried: 45,696 to 49,584 / 416,544 to
461,040. Round-robin issue with scheduled kernels: vertex 24,864 or more, setup about the same.
In setup FP and operand waits are nearly gone; what is left is fetch (one lookup in flight a warp)
and the LSU.

Placement of the 16f build (qvcut) at 63 MHz: clk_gpu 83.17 MHz, clk_pix 250.25 MHz.

### 16g. Scheduling the shaders and across branches (programs only, same hardware)

sim/sched.py now takes TEX / EMIT, so shaders are scheduled too (the written order weighs more
there: SHADER_BIAS), and looks over branches: what is in flight at the end of a block delays its
users in the next one, a value the next block needs early is urgent (at most SCHED_TAIL = 20
cycles of it), and arithmetic may move from the top of a block to the end of every block before it
when the estimate (frequency * (cycles + SCHED_SLOT * issue slots)) drops. Loads, stores, TEX and
EMIT never move over a branch. sbann joins the states of all ways into a branch target; before,
the first instruction there waited for everything in flight.

| | 16f | 16g |
|---|---|---|
| vertex N=500 | 19,968 | **19,680 (-1.4%)**, 4 instructions moved |
| 400 tris setup | 46,128 | **45,408 (-1.6%)**, 2 moved |
| MMD setup | 416,544 | **409,632 (-1.7%)** |
| MMD render (gtexf) | 1,463,856 | **1,449,888 (-1.0%)** |

0 mismatches, quick PASS, raster scene (TEXC=1 BAND=1) 0. Shaders with the kernels' settings were
slower (render 1,480,992 to 1,523,760). Setup moves by about 5% with small changes of the settings,
so differences of this size between settings are partly luck.
Known and older than this: SHADER=gtexcf (constants kept while R0 == R1) has 41 to 43 wrong pixels in
the MMD scene, with or without scheduling and with the old sbann; gtexf, the default, has none (why: §20).

### 16h. Fraction bits 5:0 of FP32-18 (F26 = 1)

FP32-18 ignores the low 6 bits of the FP32 layout and writes them as 0. The F file now stores 26
bits, and the FP unit's operands and the FMA constant have these bits tied to 0. Same cycles and
results in every sim; packs to 13,822 LUT4 (-24), 6,687 DFF (-36), 43 BSRAM (the same: a block is
36 bits wide). Little is left to gain: the FP lanes do not read these bits, and the muxes in
READ / the LSU / the integer write port carry 16-bit integers on the same wires. LDR.F + STR.F no longer
copies words that are not FP32-18 values bit for bit. Not placed.

## 17. LUT reduction: 13,822 -> 9,954 packed LUT4 (2026-12-22)

| step | packed LUT4 | DFF | clk_gpu (routed) |
|---|---|---|---|
| 16h (f26) | 13,822 | 6,687 | not placed (qvcut: 83.17 MHz) |
| synth.sh maps for area; adders / compares up to 11 bits in LUTs | 12,563 | 6,687 | 129.87 |
| ALU result select, one add / subtract chain (addsub.sv, syn/tg_map.v), fpu32r int -> float and compare | 11,707 | 6,660 | - |
| block RAM packing, tags / buffers in block RAM, no ibuf_pc, even LDR.F / STR.F, dmem_sd tags | 10,282 | 6,111 | 155.26 |
| no read-during-write bypass on the band buffers, icache; scanner row start, edge values without their 4 constant bits | **9,954** | 5,564 | **147.67** |

43 BSRAM throughout. Cycles, before -> after: vertex 19,680 -> 19,536, 400-triangle setup 45,408 -> 45,840,
MMD setup 409,632 -> 412,800, MMD render 1,449,888 -> 1,448,880. All 0 mismatches; quick PASS; raster scenes
0 mismatches; fp_exec's LUT netlist from the new mapping passes check_exec.py (GATES=1 ONLY32=1, 80,000 lanes).

- LDR.F / STR.F addresses must now be even (simulation prints SB_ERROR otherwise); the vertex kernel's
  header moved: word 5 = 4 iters, words 6..11 = the three offsets.
- The setup's +0.8 % is the refill: the missed word is looked up again instead of bypassing the cache.
- Dropping a taken branch's stale words one cycle earlier made the MMD setup 5 % slower (the warps drift
  apart less and queue at the LSU), so that cycle is kept (ib_old).
- Not taken: MEMQ = 0 (9,789 LUT4, vertex +4.4 %, setup +0.6 %, measured before the last step),
  SUBMIT = 0 (-29), aligned band_ctl bases (-34), no P stage in the LSU (setup +23 %, MMD setup +32 %).

FP + integer dual issue, counted: cycles that issue while another warp has an instruction of the other kind
ready (F-file against integer-file reads): vertex 1,815 of 17,838 (10 %), setup 2,613 of 40,657 (6 %), last
MMD launch 4,586 of 57,861 (8 %). Pairs inside one warp are not counted. The LSU has two memory ops waiting
in 65 to 70 % of the cycles, so it is the first limit.

### 17a. A wider or non-blocking data cache, estimated (simulation-only models, not built)

Cycles with models of dmem_sd (DMEM=file syn/host/sim.sh ...); every finished run has 0 mismatches:

| model | vertex | 400-tri setup | MMD setup |
|---|---|---|---|
| now | 19,536 | 45,840 | 412,800 |
| 2 banks by A[0] | 18,960 | 48,720 | 425,040 |
| 2 banks by A[5]^A[1] | 18,672 | 41,808 | 416,112 |
| hits of the same memory op served during a miss | 18,960 | 45,840 | 409,920 |
| ... and of the next op (LSU) | deadlock | 51,744 | not finished |
| 2 banks (A[5]^A[1]) + hits during a miss, both kinds in the LSU too | 18,384 | 41,952 | 417,264 |
| ideal: any number of hit addresses a cycle, hits during a miss | 18,672 | 40,800 | 408,480 |
| DMA batches (up to 4 slots a read, 2 records a write) | 19,248 | 46,992 | 407,472 |
| batches + 2 banks | 19,824 | 42,096 | 400,992 |
| batches + 2 banks + hits during a miss | 19,248 | 42,528 | 394,800 |
| batches + ideal | 18,672 | 41,520 | 393,792 |

(The deadlock: a younger load waits in the cache for a slot that the DMA only fills after the older op is done.)
In the last row the kernel runs about 367,000 cycles in the 5 launches: 254,208 issue an instruction (69 %),
the cache waits on SDRAM in about 82,000 and on an unfilled slot in 45,000. So the MMD setup is bound by the
single issue slot plus SDRAM waits, not by cache hits: 17's "the LSU is the first limit" overstated it.
Setup is 22 % of setup + render (412,800 of 1,861,680); the best row saves 1.0 % of that sum.

## 18. Traces of the current version, and of the renderer (sim only, 2026-12-22)

`XPX="-P tb.TRACE=2"` on run_setup.py traces the band renderer (warps, band_ctl, scanner, SDRAM owner,
ROP); `tools/trace_render.py trace.txt shader.s` prints where the cycles go, `tools/trace2perfetto.py`
draws both kinds (`--coarse 1`: a whole frame without the instructions). Shader gtexf, FMA = 1; all runs
0 mismatches. The Perfetto files are in elect-gombe/mmd-idf, branch profiles, profiling/2026-12-22/tiny-gpu.

| kernels, first to last issue | vertex N=500 | 400 tris setup | MMD setup |
|---|---|---|---|
| cycles (without the host's polls and gaps) | 17,838 | 40,657 | 385,337 |
| issue slot used | 54.7% | 66.1% | 66.0% |
| FP lanes used | 48.0% | 39.7% | 39.8% |
| nothing issued, all 3 warps wait for the LSU | 20.7% | 8.2% | 12.4% |
| nothing issued, 2 wait for the LSU, the third for its next instruction | 2.7% | 17.3% | 13.0% |

MMD render, 1,448,241 cycles (4,784 triangles, 30 bands of 8 lines, 7,778 triangle-bands, 30,918 quads):

| the scanner in each cycle | cycles | | of these no warp runs |
|---|---|---|---|
| has a quad, no free warp / preload port | 714,005 | 49.3% | 0 |
| no triangle: reads the y table | 298,601 | 20.6% | 289,560 |
| no triangle: tests y ranges | 124,174 | 8.6% | 120,270 |
| no triangle: fetches the record | 109,586 | 7.6% | 57,074 |
| no triangle: computes the edges | 60,420 | 4.2% | 34,516 |
| scans (load, empty quad, quad taken) | 102,480 | 7.1% | 13,757 |
| rest (Z clear, last quads, first / last band) | 38,975 | 2.7% | 37,745 |

- Every band walks the y table of all triangles: 143,520 tests for 7,778 hits (5.4%). A burst of 8 takes
  19.4 cycles, then 8 cycles of tests; nothing overlaps. 28% of the render is this walk with the warps idle.
- While quads wait, the FP lanes are 82.5% busy: 11 FP instructions, 2 cycles each, 22 cycles a quad.
  The shader is FP-bound there; the issue slot is at 62%.
- 15,210 of the 30,918 quads (49%) have no pixel that passes Z: shaded and textured for nothing.
- Texture fills (4%) and SDRAM (63% free) are not limits. Write-out never holds up the next band.
- 3,074 of the 7,778 triangle-bands (40%) hold no covered quad: fetched and set up for nothing.
- Bands 10 and 11 take 20% of the time (283,408 cycles).

(Built in §19.) From these numbers only: 32-word y bursts tested as they arrive would need about 43 cycles for
32 triangles instead of about 94, roughly 230,000 cycles (16% of the render).

## 19. The renderer's front end: y walk beside the drawing, record prefetch, early Z (2026-12-22)

| step | MMD render | 400 tris render | MMD setup | LUT4 |
|---|---|---|---|---|
| §18 | 1,448,880 | | 412,800 | 9,954 |
| y table walked beside the drawing | 1,114,224 | 191,472 | 412,800 | 10,032 |
| next record read while the scanner has the last one | 1,066,272 | 185,856 | 412,800 | |
| early Z in the scanner, MIN / MAX | **866,976 (-40%)** | 175,488 | 417,552 | **10,146** |

Setup + render: 1,861,680 -> 1,284,528 (-31%). 400 tris setup 45,840 -> 46,272, vertex 19,536 (same). DFF 5,680, BSRAM 43
(same). After routing clk_gpu 129.27 MHz, clk_pix 200.44 MHz. All pixels, records and vertices match, quick 4/4 PASS,
run_raster (5 and 400 triangles) 0 mismatches. Not run on the board.

- **y walk** (band_ctl.sv): an SDRAM client of its own reads the y table 32 triangles a burst (ABASE must be 32-word
  aligned), tests each word as it comes and queues the hits (16 entries, LUT RAM shared with the submit phase's y words).
  It goes on into the next band. A hit that finds the queue full is read again later.
- **Record prefetch**: with ATTR = 0 a record goes to the constant memory and band_ctl's own registers, so the next one is
  asked for while the shadow registers are being written. The constant memory's word counter is now reset per record: a
  record dropped for an empty x box used to leave it in the middle.
- **Early Z** (raster.sv, ATTR = 0): record word 15 bits 15:0 hold the least depth of the three vertices (a host submit
  writes 0: off). A covered quad first reads the Z banks (one cycle, when the ROP does not) and is dropped if the least
  depth is not nearer than any covered pixel's Z. 9,552 of the MMD's 30,918 quads never reach a warp. The ROP still tests.
  It relies on the shader's Z not coming out below the least vertex depth by rounding: true for every pixel of the scenes
  mmd, many, floor and bigfloor; random triangles: §20.
- **MIN / MAX rd, rs, rt** (group 0, sub-ops 10, 11; signed): the setup kernel went from 216 to 202 instructions with the
  least depth added. With the 4-instruction form the scheduler ran out of integer registers and silently left the kernel
  in its written order (MMD setup 548,016); it now keeps more registers free and tries again. Setup latencies 9 / 5 / 34.

Not taken:
- x, y as FP numbers from the launcher (saves the shader's two FCVT): +158 LUT, render -1.1% alone and +0.9% with early Z.
- A Z test inside the shader: the Z chain is as long as u's and v's, a kill saves only a few cycles.
- 4 warps: 400 tris render -1% (-6% with the FP preload), but the MMD setup kernel hangs with 4 warps (fixed, §21).

## 20. Constant slots, gtexcf's wrong pixels, early Z on slivers (2026-12-22)

- **A slot could be overwritten while a warp still used it** (raster.sv, fixed). The constants go round 8 slots and
  nothing looked at the warps: when enough triangles without a quad to draw follow one another, the slot of a triangle a
  warp still draws is written again. Now the next record is asked for only when no warp holds its slot (`slot_ok`).
  Scene `slots` with shader `gslow` (gtexf that waits about 1,000 cycles before it reads its constants): 46 overwrites
  and 48 wrong pixels before, 0 and 0 after. With gtexf it never happened (MMD, 400 tris, slots: 0 overwrites without
  the fix), so cycles are the same: MMD render 866,976, 400 tris 175,488. LUT4 10,146 -> 10,150, DFF 5,680 -> 5,690.
  Not routed again. A simulation check (TINYGPU_STATS) prints an ERROR line if it ever happens.
- **SHADER=gtexcf** (183 wrong pixels in the MMD scene now): it keeps its constants while R1, the slot's address, is the
  same, but the slot may hold another triangle by then. With a generation number in R1's free bits (trial, not kept) 1
  wrong pixel is left, a depth tie (next point). Not worth fixing: 909,888 cycles against gtexf's 866,976. Use gtexf.
- **Depth ties**: the ROP takes quads in the order the warps finish, so of two triangles with the same Z at a pixel either
  may win; the model takes the first. 197 of the MMD's 26,643 drawn pixels have a tie of different colours in front.
  gtexf happened to match the model on all of them; that is not guaranteed.
- **Early Z**: exact model of random triangles, shader Z against the least vertex depth. Small, thin (1 to 6 px) and sliver
  (0.1 to 1.5 px wide, 20 to 300 px long) ones, about 4,500 with 447,000 pixels: never below. Large ones reaching far off the
  screen (1,972): never. Needles 300 to 1,800 px long with almost no area: 14 of 66,918 pixels, by up to 992 of 65,536.
- syn/host/sim.sh dropped the lines with ERROR from the simulator's output (it kept only "rror"); fixed.

## 21. Two hangs: the setup kernel's slots, the instruction cache (2026-12-22)

**Setup kernel, dmem_sd's 128 slots.** A load of a slot 128 or more ahead of the oldest record not written out waits in
dmem_sd's lookup, and with it every later access of the one shared LSU. If the oldest record still needs an access, that is a
deadlock. A block does CHUNK / 128 iterations of 4 triangles; with CHUNK = 1024 (8 iterations) two blocks taken while a third
was in its last iteration were enough: MMD with 4 warps stopped with triangle 28 open and a load of 162. CHUNK is 512 now:

| MMD setup | farthest slot read ahead of the oldest record | cycles |
|---|---|---|
| 3 warps, CHUNK 1024 (before) | **130: it waited, and got out by luck** | 417,552 |
| 3 warps, CHUNK 512 | 69 | 419,232 (+0.4%) |
| 4 warps, CHUNK 1024 | deadlock | - |
| 4 warps, CHUNK 512 | 101 | 420,672 |
| 5 warps, CHUNK 512 | 131 (waits) | 449,040 |

It is a margin, not a guarantee: a host must use 512 triangles a launch (or fewer) with this kernel, and more than 4 warps need
a smaller CHUNK. The vertex kernel stays at 19 (N=500) and 35 (N=1000). tb_host prints the distance after every run, and a
load that waits 20,000 cycles ends the run with an ERROR line. 4 warps, MMD render: 858,192 (-1.0%).

**Instruction cache (core_pipe_wide.sv).** A lookup in the cycle its line is written cannot use what it read (`lk_bad`). It
counted as a miss and fetched the same word again; with a fast program memory and 4 warps in step this went on for ever (all
warps at pc 2 and 3 of the fog shader), while the other warps' misses found the refill unit busy. Such a lookup is now only
repeated. run_raster's fog, fog_ops and persp hung and pass now (SB = 0 and 2; persp also with BAND). The board's setup never
showed it; its cycles are the same (MMD render 866,976, 400 tris 46,272 + 175,488, vertex 19,536).

**run_raster.py.** Builds again without BAND / TEXC (Verilator rejects names of parts that are not built: `ifdefs in
tb_raster.v); refuses GEN=1 without BAND=1 (only band_ctl has the vertex-form edges) and g* shaders without GEN=1, which
hung; deletes the last run's fb.hex first. run_setup.py refuses scenes with more vertices than region 0 holds (NTRI > 3640
gave wrong records).

All pixels, records and vertices match, quick 4/4 PASS. LUT4 10,151, DFF 5,690, BSRAM 43; after routing clk_gpu 146.41 MHz,
clk_pix 191.35 MHz (63 and 25.2 needed), with §20's change in it. Not run on the board.

## 22. Whole-frame work: vertices on chip, launch list, lighter setup, nearest first, shorter y walk (2026-12-22)

MMD frame (4,784 triangles, 5,036 vertices), vertex kernel + setup + render, `syn/host/run_frame.py`, simulated. Every step: records and
pixels 0 mismatches (pixels where two triangles have the same depth are counted apart, "ties").

| step | vertices + setup | render |
|---|---|---|
| before: vertices through SDRAM, every launch set over SPI | 628,272 | 866,976 |
| launch list | 552,336 | |
| vertices in the texture cache's data memory | 474,144 | 866,976 |
| setup kernel 196 -> 110 instructions a loop | 426,192 | 868,272 |
| slot DMA in longer bursts, no conflict of header and matrix, y lines without a fill | 400,992 | |
| nearest depth class of the queue first | 407,184 | 831,408 |
| y walk skips chunks | | 712,608 |
| queue of 32, record used as it arrives | | **671,568** |

Sum 1,495,248 -> **1,078,752 (-28%)**, 17.1 ms at 63 MHz (texture upload and the shader's program load not in it). Turned about its y axis
(`ROTY=`): 90 degrees 963,696, 180 1,088,112, 270 940,368. LUT4 10,151 -> 10,748, DFF 5,757, BSRAM 43 -> 42; after routing
clk_gpu 126.47 MHz (the y walk's new pointer logic is the longest path; 146 before), clk_pix 179.79 MHz. Not run on the board.

- **Vertex memory** (dmem_sd `VM`, tex_cache `vm_*`): the texture cache's 4096 x 16 data memory is idle while kernels run. Region 0's
  upper half is now a ring of 1024 vertices in it (x, y, depth, one word free). The host's lists alternate vertex batches and the triangles
  that have all their vertices (20 launches for the MMD; `plan()` in run_frame.py); a vertex must not be overwritten while a later
  triangle needs it (the MMD's reach back 711 at most). 2048 vertices in block RAMs of its own were only 1% faster.
- **Launch list** (CTRL A = 7, spi_host.sv): descriptors of 8 words in SDRAM, run one after the other. A launch over SPI costs about
  4,000 cycles. They do not change from frame to frame.
- **Setup kernel**: band_ctl now makes the edges' differences, the winding (sign of the area, record word 12) and the lines from the
  vertices; the triangle list has u0, u1 - u0, u2 - u0 (and v) ready as FP32-18; the depth is signed from the vertex kernel on.
  Zero-area triangles are no longer sorted out: they cover no pixel.
- **Region 3's upper half**: a store that misses takes the line without reading it. Only for arrays written in full, with no other address
  on the same cache lines (at most 496 triangles a launch, the header on line 62).
- **Nearest first**: 4 bits of the least depth in the y table word (base and shift per frame in the setup header). While a triangle is drawn,
  band_ctl looks through its hit queue and draws the nearest class next, so early Z drops more. In a model, quads that reach a warp: -12 to
  -33% (4 views) with 16 entries, -24 to -52% with a full sort.
- **y walk**: the first band's walk notes the first and last band of every 32 triangles (one BSRAM); later bands skip chunks that do not
  reach them: 674 chunk reads instead of 4,500. Good while neighbours in the list are neighbours on the screen.
- **BSRAM**: one FRCP table (two ports) for two lanes, and no texture upload buffer in the board build (`TEXUP=0`; the host writes
  textures to SDRAM itself): -2.
- `XPX=-DMON` and `tools/mon.py` print how busy the units are. Now, vertex / setup / render: FP lanes 69 / 45 / 58%, issue slot 74 / 52 / 45%,
  LSU 60 / 78 / 0%, SDRAM 53 / 64 / 43%.

Not taken: a fixed order of the triangles in the list. Reversed it was 11% fewer quads from the front, but 47% more from one side.

**A 126 MHz clock (estimate).** The board's PLL already makes 126 MHz and halves it for clk_gpu and the SDRAM. With the SDRAM controller at
cycle counts for 126 MHz (CL 3, tRP and tRCD 3, tRFC 9, refresh every 1,400) the same frame takes 1,098,480 cycles (+1.8%), 8.7 ms, 0
mismatches. Open: the SDRAM die's limits (its AC timings are not in the FPGA's data sheet), the read capture with the
inverted clock, and routing with 126 MHz as the target (126.47 MHz with 63 as the target leaves no margin).

## 23. Wrong clock frequencies; GPU at twice the SDRAM's clock (2026-12-23)

**nextpnr 0.11.1 (yowasp 0.11.1.0.post826) does not time LUT1, LUT2 and LUT3.** 25 LUT2 in a row between two flip-flops, all of them
placed, are "1154 MHz"; the same netlist with the cells named LUT4 is 55 MHz. Fixed upstream on 2026-10-17 (YosysHQ/nextpnr e677d5c3),
later than the last release; LUT RAM and dual-port BSRAM timing were completed after that too. `syn/lut4ize.py` (now in
syn/exp_pnr.sh) turns LUT1 .. LUT3 into LUT4 before nextpnr. 65% of this design's LUTs are of these kinds, more since the area mapping of §17,
which is why the reported clock went up there (83 -> 124 MHz).

Build h126 (10,805 LUT4, HALF = 1, 126 MHz asked for): reported 128.11 MHz, really **clk_gpu 47.95 MHz, clk_pix 74.50 MHz** (25.2
needed). The board's 63 MHz is not reached either. Longest path, 20.9 ns: the choice of the warp that issues, its hazards, the branch result,
the instruction buffer's clock enable. The multipliers (MULT18X18 without their registers) have no timing in any nextpnr version, and the
data sheet (DS102 table 3-15) gives none for the unregistered mode: paths through them are still not checked.

**HALF = 1** (sdram_ctrl, band_host_system, fpga_band_host; default 0): clk is twice the SDRAM's clock; the controller moves on every
second edge. Simulated, 0 mismatches: 1,344,576 cycles, then 1,294,080 with the three changes below. It needs the core to reach 126 MHz, so
it is far away for now.
- sdram_ctrl takes a request for another bank while the last row still closes (also with HALF = 0: 1,078,752 -> 1,073,568).
- The launch descriptor tells the DMA how many entries the list has (word 1 bits 28:16): it no longer reads up to 128 past the end.
- HALF = 1: band_ctl asks for the next record earlier.

## 24. 63 MHz with a timing analysis that sees all LUTs (2026-12-23)

OSS CAD Suite 2026-12-22 (nextpnr 0.11.1-224-ga3fdf752): 25 LUT2, LUT3 or LUT4 in a row are all 54 to 56 MHz now. syn/exp_pnr.sh uses it if it is
in ../oss-cad-suite-dl/oss-cad-suite (or `OSS=`), else the old one with lut4ize.py; it writes report.json with every endpoint's arrival.

| build | change | LUT4 | clk_gpu |
|---|---|---|---|
| k63 | §23 as it was, area mapping | 10,798 | 45.74 MHz |
| m5 | synth_gowin's own delay-driven mapping, wide LUTs (synth.sh's default again) | 12,050 | 51.71 |
| n1 | the warp choice was `(last + k) % 3` on 32 bits: small constant tables; dispatch gives out one block a cycle | 12,477 | 59.89 |
| n2 | dmem picks the next request without the tag result; edge start values, FRCP rounding, shift decode a step earlier | 12,158 | 63.75 |
| n3 | edge start values through a register, FP / memory / TEX class of the issued instruction from a one-hot | 12,288 (59%) | **65.12** |

n3: DFF 5,794, BSRAM 42, MULT18X18 20, clk_pix 68.93 MHz (25.2 needed). Cycles: MMD vertices + setup 405,456, render 670,704, sum 1,076,160
(17.1 ms at 63 MHz); 90 degrees 961,392, 180 1,085,520; all checks 0 mismatches. The area mapping (`LUTOPT=1 SYNOPT=-nowidelut`) is about 1,300 LUT4
smaller and too slow.

**Not covered:** nextpnr has no timing for the multipliers. A rough estimate on the netlist (scratch script, 4.5 ns assumed for a MULT18X18, the
real figure is not in the data sheet) has its worst such path a little longer than the worst path without a multiplier, so it may
or may not fit 15.9 ns. The SDRAM and SPI pins are not constrained. Not run on the board.

## 25. Gowin's own tool: real timing, multipliers and pins included (2026-12-23)

Gowin EDA 1.9.11.03 Education (free, macOS, no licence, supports GW2AR-LV18QN88C8/I7) places, routes and times this design in about two minutes:

```
syn/gowin/run.sh n3            # places the Yosys netlist syn/build/lutexp_n3/top.json
RTL=1 syn/gowin/run.sh g1      # Gowin's own synthesis from the sources  -> syn/build/gowin_g1/prj/impl/pnr/prj.fs
python3 syn/gowin/slacks.py syn/build/gowin_g1     # worst slack for each pair of clocks
python3 syn/gowin/paths.py  syn/build/gowin_g1     # setup paths grouped by registers;  path.py DIR N: one path, cell by cell
```

It times every cell at the slow corner (0.95 V, 85 C). An unregistered MULT18X18 is 3.64 ns there (4.5 was assumed in §24).
**The 65.12 MHz of §24 was still too high**: the same netlist (n3) gets 49.96 MHz.

| build | change | Logic | clk_gpu |
|---|---|---|---|
| n3 | §24's Yosys netlist | 12,009 | 49.96 MHz |
| rtl | Gowin's synthesis from the sources | 11,808 | 52.84 |
| rtl2 | dmem compares a waiting request's registered address; an exact result (shifted by 2 or more) goes around the FP rounding adder | 11,808 | 54.15 |
| rtl3 | lane enables from a register; port reservations hold back TEX / load / preload instead of the decoded write-back | 11,736 | 61.35 |
| rtl4 | memory and FP ops decoded a stage earlier | 11,753 | 63.00 |
| g1 | dmem: cache accesses answered a cycle later (not behind the tag), slot-ready from one subtraction, lowest channel first; SDRAM clock below | **11,653 (56%)** | **63.12**, 0 violations |

g1: 5,202 registers, 42 BSRAM, 10.5 of 24 DSP blocks, clk_pix 73.96 MHz (25.2 needed). The tool stops improving once the constraint is met, so the
margin over 63 MHz is always small; it is a margin at the slow corner.

**Cost in cycles:** the later answer of cached accesses makes the vertex kernel 21,840 cycles instead of 19,248 (N=500) and MMD's vertices + setup
423,744 instead of 405,456; a frame is about 1.7 % longer.

**SDRAM clock.** The clock pin had clk_gpu inverted. Its output buffer alone takes 3.7 ns, more than the 1.8 ns the read data has to spare
(access time 6.0 ns assumed: a typical figure for such a part, not one from Gowin). It now comes from a flip-flop at the pin on the PLL's CLKOUTP, 2.5 ns after clk_gpu, and rises
8.67 ns after it at the pin: 0.95 ns to spare for commands and write data, 1.09 ns for read data. The clock's figure is written into
syn/gowin/band_host.sdc by hand, since the tool takes a clock on a port as ideal: update it when the PLL phase or the pin's logic changes.

**What the tool needed:** no read-first block RAM on this chip and no inferred byte enables (src/ram_be2.sv names the primitive), its own RAM attributes, no initialiser
that is not a constant (syn/gowin/rtl_src.py copies the sources with these changes); a TMDS pair as one constraint.

**Checks:** `sim/check.sh` runs all of them side by side (four at a time: 3 min 22 s): the MMD frame at 0, 90, 180 and 270 degrees, setup, vertices, run_quick, five
run_raster scenes, all 0 mismatches. An intermediate version answered cached loads with another request's word; the whole-frame test did not see it, run_setup.py did.

**The netlist itself** (prj.vo, after place and route, with Gowin's cell models): `sim/check.sh nvtx` runs a test on it, `rvtx` the same test on the
board top from the sources (`NET=` in syn/host/sim.sh, syn/gowin/net_tb.py). Matrix kernel: 0 mismatches. Vertex kernel, N=500: 0 mismatches and
22,128 cycles in both. No delays in it (the timing report covers those); it runs at about 300 to 800 cycles a second.

The board top also reads the frame for the display all the time, which the other tests leave out: a frame is 437,424 + 681,360 = **1,118,784 cycles, 17.8 ms**
(2.2 % more).

A small scene on the netlist (`nsmall`: setup and drawing of 40 triangles, 9 min): records and pixels 0 mismatches. The pixel clock stands still
there (net_tb.py `-video` lets it run).

**Units over the MMD frame** (`XPX=-DMON`, tools/mon.py; per cent of the phase's cycles):

| | vertices (135,029) | setup (287,607) | drawing (670,161) |
|---|---|---|---|
| FP lanes | 63.5 | 44.3 | 58.0 |
| integer lanes, branches, TEX | 11.7 | 12.9 | 15.8 |
| LSU | 81.7 | 80.7 | 0 |
| data memory | 63.9 | 68.3 | 0 |
| raster unit walks quads / loads a quad | 0 | 0 | 75.9 / 8.2 |
| texture look-up / pixel write | 0 | 0 | 2.7 / 2.6 |
| SDRAM | 41.6 | 52.2 | 42.5 |

Textures now go straight into the SDRAM model in the simulations (FASTM; two thirds of the simulated cycles were their SPI upload); `sim/check.sh spi` still sends them.

**Not covered:** the SPI pins, the assumed SDRAM figures, the board.

## 26. 60 frames a second: four warps, four FP lanes, one more FP stage (2026-12-23)

Cycles for the MMD frame without the display's reads (`frame0`), 0 mismatches each:

| warps | FP lanes | FP_FPIPE | vertices + setup | drawing | sum | clk_gpu |
|---|---|---|---|---|---|---|
| 3 | 2 | 2 | 423,744 | 670,848 | 1,094,592 | 63.12 MHz |
| 4 | 2 | 2 | 407,328 | 662,496 | 1,069,824 | - |
| 3 | 4 | 2 | 420,000 | 599,424 | 1,019,424 | 56.41 |
| 4 | 4 | 2 | 405,456 | 574,656 | 980,112 | 59.71 |
| **4** | **4** | **3** | 404,880 | 580,416 | **985,296** | **63.20, 0 violations** |

FP_FPIPE = 3 puts a register behind the adder and its leading-one search, and behind FRCP's sum. With four lanes an instruction needs one pass instead of two, so the
latency is that of the old build. The kernels and shaders are scheduled for it with LFP=10.

Build p3 (`RTL=1 syn/gowin/run.sh p3`, these are its defaults now): Logic 13,871 (67%), registers 6,097, BSRAM 44 of 46, DSP 18.5 of 24, CLS 85%.

With the display's reads (`rframe0` ...), the time that counts, at 63 MHz:

| angle | cycles | ms | frames/s |
|---|---|---|---|
| 0 | 1,011,216 | 16.05 | 62.3 |
| 90 | 932,448 | 14.80 | 67.6 |
| 180 | 1,019,568 | 16.18 | 61.8 |
| 270 | 914,448 | 14.52 | 68.9 |

Where drawing goes now (tools/mon.py): the quad walker waits for a free warp 45% of the time and for a triangle's record 23%, steps past empty quads 10%, waits for
the Z buffer 9%.

## 27. 69 frames a second: a shorter pixel shader, records read ahead (2026-12-23)

`gtexq`, the shader of `gtexf` in 11 instructions instead of 17, the same arithmetic (the images are bit-exact):

- the raster unit writes x and y as FP32 to F0 and F1 beside R1 and R2 (FPIN; a preload count of 2 leaves R3 out): no FCVT of the coordinates;
- `FMAC.32 Fd, Fs, #k` = Fs * C[k] + C[k-1]: the plane's constant term from a second copy of the constant memory (one BSRAM): no LDC.F;
- `EMITRZ` inverts the depth's top bit: no ADD of 0x8000.

band_ctl.sv reads triangle records on its own now: constants go straight to the constant memory, the vertices wait in a buffer of their own until the edge unit takes
them, and the next record is asked for then. A slot number travels with each triangle (n_slot, t_slot, pend_slot, s_slot in raster.sv).

| build | vertices + setup | drawing | sum | clk_gpu |
|---|---|---|---|---|
| p3 (section 26) | 404,880 | 580,416 | 985,296 | 63.20 MHz |
| q1: gtexq | 404,880 | 522,096 | 926,976 | 58.64 |
| **r1**: and records read ahead | 404,880 | 488,256 | **893,136** | **63.46, 0 violations** |

r1: Logic 14,003 (68%), registers 6,424, BSRAM 45 of 46, DSP 18.5 of 24. With the display's reads:

| angle | cycles | ms | frames/s |
|---|---|---|---|
| 0 | 916,176 | 14.54 | 68.8 |
| 90 | 867,936 | 13.78 | 72.6 |
| 180 | 936,048 | 14.86 | 67.3 |
| 270 | 847,056 | 13.45 | 74.4 |

`sim/check.sh`: all 0 mismatches. The placed netlists of p3 and r1 pass `nsmall` (setup and drawing of 40 triangles).

What is left of drawing: 42% no free warp, 21% waiting for a triangle (half of it the edge unit's 13 cycles a triangle), 12% empty quads, 11% the Z buffer's answer.

**Software pipelining** (several quads of work in flight in one warp) was looked at through its hardware equivalent, more warps: drawing takes 472,848 cycles with
5 warps and 445,920 with 8, against 488,256 with 4: at most 9% of drawing, 5% of a frame. No more registers are needed for it: the pixel shader uses 5 of the 32
FP registers. The vertex and setup kernels wait for an FP result only about 1.5% of the time, so they would gain nothing. More than 5 warps also need shorter setup launches (the
shared slots).

## 28. 74 frames a second: two lanes at once from the data memory (2026-12-23)

dmem_sd.sv takes a second request along with the first (`PAR`) and answers both in the same cycle when it can, with no more BSRAM:

- the vertex memory uses the texture cache memory's second port, idle while kernels run: any two addresses;
- the shared memory is two banks now, by the slot's lowest bit. The lanes work on slots in a row, so neighbours always meet different banks. (Four banks would leave the
  DMA 16 bits a cycle instead of 32.)

If the second request does not fit it is chosen again a cycle later.

| PAR | vertices | setup | vertices + setup | drawing | sum |
|---|---|---|---|---|---|
| 0 | 127,488 | 276,344 | 404,880 | 488,256 | 893,136 |
| 1: vertex memory | 123,963 | 264,356 | 389,472 | 488,112 | 877,584 |
| **2: and the shared memory** | 119,418 | 219,210 | **339,792** | 489,120 | **828,912** |

Build l1: **63.32 MHz, 0 violations**, Logic 14,861 (72%), registers 6,477, BSRAM 45 of 46, DSP 18.5 of 24. With the display's reads:

| angle | cycles | ms | frames/s |
|---|---|---|---|
| 0 | 852,384 | 13.53 | 73.9 |
| 90 | 808,032 | 12.83 | 78.0 |
| 180 | 872,256 | 13.85 | 72.2 |
| 270 | 782,976 | 12.43 | 80.5 |

All checks 0 mismatches.

tools/mon.py counted two cycles an FP instruction, right for 2 FP lanes only: with 4 lanes its "FP lanes" line was twice too high. Now (`FPL=`): vertices 36%, setup 29%,
drawing 32%.

## 29. 80 frames a second: an edge a cycle, a quad queue, faster instruction fetch (2026-12-23)

| change | vertices + setup | drawing | sum | clk_gpu |
|---|---|---|---|---|
| l1 (section 28) | 339,792 | 489,120 | 828,912 | 63.32 MHz |
| the edge unit takes 6 cycles a triangle instead of 13 (one more multiplier, its own way into the shadow registers); two records asked for ahead | 339,792 | 482,928 | 822,720 | |
| m1: covered quads wait in a queue of 4 for a warp (8 or 16 give nothing more) | 339,792 | 448,368 | 788,160 | 63.79 |
| a warp that is done is reset for one cycle and fetches its next run's first instructions while it waits | 339,792 | 435,264 | 775,056 | |
| **h2**: a warp may fetch every cycle: the word after the one being looked up is asked for when no warp needs a look-up | 330,144 | 435,120 | **765,264** | **63.05, 0 violations** |

h2: Logic 14,911 (72%), registers 6,518, BSRAM 45 of 46, DSP 20 of 24, CLS 86%. Routing took over 20 minutes instead of a few: the chip is getting full.
With the display's reads:

| angle | cycles | ms | frames/s |
|---|---|---|---|
| 0 | 789,168 | 12.53 | 79.8 |
| 90 | 769,440 | 12.21 | 81.9 |
| 180 | 809,760 | 12.85 | 77.8 |
| 270 | 746,256 | 11.85 | 84.4 |

All checks 0 mismatches.

## 30. Less logic, more slack (2026-12-23)

- `SUBMIT=0` (no triangles from the host, the setup kernel writes the records) now also drops the record copy in raster.sv: 550 registers and their logic;
- `HASCMP=0`: no FCMP; no program here uses it;
- FRCP's table is a named two-port block RAM in Gowin's build: its synthesis had made two ROMs of each (2 BSRAM less);
- the scanner loads the next triangle a cycle after the last quad: 200 registers' enables had waited for the edges' signs. Costs 0.26% of a frame.

| build | Logic | registers | BSRAM | clk_gpu | worst slack |
|---|---|---|---|---|---|
| h2 | 14,911 (72%) | 6,518 | 45 | 63.05 MHz | 0.01 ns |
| c1: without the last item | 14,414 | 5,917 | 43 | 62.07 | -0.24 |
| **c2** | **14,303 (69%)** | 5,917 | **43** | **63.81, 0 violations** | 0.20 |

With the display's reads: 0 degrees 794,352 cycles (79.3 frames/s), 90 degrees 768,144 cycles (82.0 frames/s), 180 degrees 809,616 cycles (77.8 frames/s), 270 degrees 747,840 cycles (84.2 frames/s).
`sim/check.sh` 18 of 18 and `nsmall` on the placed netlist: 0 mismatches.

## 31. What a LUT buys; more warps (2026-12-23)

Measured one at a time against c2 (767,280 cycles; 14,206 after Gowin's synthesis, before placing):

| part | logic | frame without it | cycles a LUT |
|---|---|---|---|
| early Z | 61 | +19.0% | 2,400 |
| second lane of the data memory, both memories (about) | 860 | +8 to 9% | 75 |
| FP lanes 3 and 4 | 1,524 | +14.5% | 73 |
| hit queue of 32 instead of 16 (nearest triangle first) | 138 | +1.1% | 61 |
| texture requests at once: 3 instead of 1 | 649 | +3.5% | 41 |
| ... 3 instead of 2 | 159 | +0.5% | 24 |
| **a fifth warp** | +429 | **-1.3%** with it | 23 |
| **eight warps** | +1,414 | **-2.4%** with them | 13 |

So more warps are the poorest use of logic measured, and shrinking something else for them loses as much as it gains. Kernels gain nothing: they issue in 70 to 77% of
all cycles already. Eight threads a warp would need about 16 more block RAMs (3 are free).

`CWARPS` (gpu.sv, 4): kernels use at most this many warps, the others only draw, so builds with more than 5 warps no longer run out of shared slots.
`STEP=syn syn/gowin/run.sh NAME` stops after synthesis.

## 32. 85 frames a second: triangles without a pixel, the depth buffer (2026-12-23)

A trace of c2 (`XPX="-P tb.TRACE=3"`, tools/trace2perfetto.py, tools/trace_render.py) showed that 65% of the triangles read in a band paint nothing: 40% have no pixel
centre, 26% are hidden. Two bands of 30 took 29% of the drawing time.

| change | vertices + setup | drawing | sum |
|---|---|---|---|
| c2 | 330,144 | 437,136 | 767,280 |
| the y table holds exactly the rows of pixel centres (max y - 8 instead of + 8, the first row rounded up in band_ctl): triangles between two rows are in no band, others in fewer; the x box likewise | 330,144 | 397,392 | 727,536 |
| early Z reads the next quad's depth while the present one's is looked at | 330,144 | 393,072 | 723,216 |
| **d2**: the depth buffer is cleared through both ports: 320 cycles a band instead of 640 | 330,144 | 383,712 | **713,856** |

The first line costs no instruction and no logic: triangles in bands go from 7,803 to 6,301 (4,704 really cover a pixel). A test of the columns in the setup kernel would only reach 6,035
and takes about 10 instructions.

d2: **63.57 MHz, 0 violations**, Logic 14,541 (71%), registers 5,921, BSRAM 43 of 46, DSP 20 of 24. With the display's reads:

| angle | cycles | ms | frames/s |
|---|---|---|---|
| 0 | 741,792 | 11.77 | 84.9 |
| 90 | 724,800 | 11.50 | 86.9 |
| 180 | 760,944 | 12.08 | 82.8 |
| 270 | 691,680 | 10.98 | 91.1 |

`sim/check.sh` 19 of 19, 0 mismatches. Six pixels of the image changed against c2, all where triangles have the same depth and the order of drawing decides.

## 33. Bands of 12 lines in the same block RAMs (2026-12-23)

A bank had 256 columns a row and used 160. Packed (word = 160 r + x / 2), the 1,024 words of 8 lines hold 12 lines (960 words): 20 bands instead of 30, no more BSRAM
(`BANDS12`, raster.sv; 16 lines would need twice as many). Triangles in bands: 6,301 -> 5,375.

| build | drawing | sum | Logic | BSRAM | clk_gpu | worst slack |
|---|---|---|---|---|---|---|
| d2 | 383,712 | 713,856 | 14,541 | 43 | 63.57 MHz | 0.14 ns |
| **e1** | 373,056 | **703,200** | 14,531 | 43 | **63.01, 0 violations** | 0.003 |

With the display's reads: 0 degrees 729,696 cycles (86.3 frames/s), 90 692,976 (90.9), 180 740,352 (85.1), 270 666,048 (94.6). All checks 0 mismatches.
The slack is gone again; the tightest path (a load's address to the vertex memory) is not part of this change, so that is the placement's luck.


## 34. 100 frames a second: a pixel in 8 instructions, two triangles a record (2026-12-23)

Four steps, 4 warps and 43 BSRAM as before. Cycles of the MMD frame at 0 degrees, display off:

| step | vertices + setup | drawing | sum |
|---|---|---|---|
| e1 (33) | 330,144 | 373,056 | 703,200 |
| FMAI: a fused multiply-add whose result goes to the integer file as a 16-bit number; `gtexi`, 8 instructions a quad (gtexq: 11) | 330,144 | 323,376 | 653,520 |
| planes start at the triangle's first vertex | 317,616 | 323,664 | 641,280 |
| FCVT to integer uses FMAI's converter, the one in the FP lanes is gone | 317,760 | 323,088 | 640,848 |
| **two triangles a record** (`PAIRS=1`) | 290,544 | 304,224 | **594,768** |

**Planes from the first vertex.** The setup kernel moved every plane to pixel (0, 0): 19 of its 117 instructions. Now the raster unit gives the shader the pixel's distance
from the first vertex (F0, F1, in 1/16 pixel). Only `gtexq` and `gtexi` can draw these records.

**Pairs.** Triangles v0 v1 v2 and v0 v2 v3 share an edge, so they share vertices, the y range and the record. The host pairs the model's triangles once (`make_pairs`,
greedy): 4,784 triangles become 2,656 records, 528 of them with one triangle (v3 = v0).

- Setup: 157 instructions a pair instead of 2 x 98.
- Reading a record: 24 words, 31 bus cycles, instead of 2 x 23.
- band_ctl takes the two triangles one after the other, each with its own constant slot (16 slots now), and works out each one's rows from its vertices.
- Setup was slower at first (211,349 cycles instead of 198,778): a pair has two slots, so all four lanes asked the same bank of the shared memory. The bank is now address bit 6
  (192,777). Writing out only the 24 words needed gave 172,489.
- Four iterations a block deadlock on the 128 slots (3 as well); two are the limit with 4 warps.

**Placed** (build p1, Gowin 1.9.11.03): 63.34 MHz, no setup or hold violation, worst slack 0.084 ns, Logic 15,549 (75%, e1: 14,531), registers 6,239, BSRAM 43, DSP 16.
The small scene (40 records, 60 triangles) on this netlist: records and pixels match, 0 mismatches. The whole frame was not run on it.
In synthesis alone the pairs cost 137 LUT and `gtexi` about 490; the shared converter saved 310 in the lanes and lost most of it again in the core and the raster unit.

With the display's reads (all 0 mismatches):

| | e1 | p1 |
|---|---|---|
| 0 degrees | 729,696 (86.3 frames/s) | 622,416 (101.2) |
| 90 | 692,976 (90.9) | 578,208 (109.0) |
| 180 | 740,352 (85.1) | 624,864 (100.8) |
| 270 | 666,048 (94.6) | 569,424 (110.6) |

Tried and left out: 6 warps (-4.1%, did not finish routing in over an hour), 4 or 8 records read ahead (-0.4%, -0.9%), 32 constant slots without pairs (nothing), keeping the SDRAM row open (-0.15%).

**How full the quads are** (`STATS=1 run_frame.py`, simulation only, display off, 0 degrees). 30,918 covered quads, 13,161 dropped by early Z, 17,757 given to a warp:

| pixels in the quad | 0 | 1 | 2 | 3 | 4 | pixels |
|---|---|---|---|---|---|---|
| covered | - | 20.7% | 22.6% | 10.6% | 46.2% | 50,118 |
| pass the Z test | 37.1% | 11.9% | 14.3% | 5.7% | 30.9% | 32,194 |

Of the lanes 29.4% are outside the triangle, 25.2% behind, 45.3% write: 0.106 pixels a cycle over the whole drawing, 0.145 while a warp runs. (One instruction a cycle and 8 a quad allow 0.5.)
The largest loss is the 37% of quads that write nothing: early Z compares with the triangle's least depth, not the quad's.

## 35. A frame of a real motion, four textures (2026-12-23)

Everything up to here drew the model standing still: one matrix (the camera) for all vertices and one 128 x 128 texture for all materials, upside down.
No hardware changed in this section, and nothing here has been run on the board.

**Matrices.** `POSE=file` takes a frame of a motion: the skin matrices of mmd-idf's PC build (bones and pre-blended BDEF2 pairs; the kernel still takes one matrix a vertex).
355 matrices are in use, 34% of the vertices have a blended one, and only 34% of the groups of 4 vertices share one matrix. The vertex kernel takes 233,229 cycles instead of
116,976: the lanes ask for different words (3,229 cache misses instead of 30). `VSORT=128`, every 128 vertices sorted by matrix (the host does it once a model), gives 174,266.
(256: the vertices of a triangle can get too far apart for the 1,024-vertex ring.)

**Textures.** The model's four 256 x 256 textures, each at 128 x 128 in a quarter of one 256 x 256 texture, the largest the cache takes; every triangle samples its material's.
`TEXSET=0` gives the old one. The colour that is transparent on the ESP32 is filled from its neighbours. Drawing the still pose: 304,224 -> 310,560 cycles.

With the display's reads, 0 mismatches:

| frame | vertices + setup | drawing | sum | frames/s at 63 MHz |
|---|---|---|---|---|
| still pose, one texture (34) | 310,128 | 312,288 | 622,416 | 101.2 |
| still pose, four textures | 310,128 | 319,056 | 629,184 | 100.1 |
| motion at 10 s, its camera, VSORT=128 | 370,752 | 368,592 | 739,344 | 85.2 |
| motion at 25 s | 370,752 | 368,160 | 738,912 | 85.3 |
| motion at 25 s, vertices not sorted | 431,664 | 367,728 | 799,392 | 78.8 |
| motion at 85 s (the model is small) | 370,752 | 257,712 | 628,464 | 100.2 |

Not included: the host's work (bones, physics, blending the pairs) and sending 355 matrices, 22,720 bytes, a frame.

## 36. The GPU blends the bone matrices (2026-12-23)

`GPUMIX=1` (default with POSE): one more launch before the vertices (`kernel_mix` in syn/host/run_vtx.py) makes the matrix of every BDEF2 pair in use, a wa + b wb, one thread a pair.
244 pairs serve 1,723 vertices, so this is much less work than blending at every vertex, and the vertex kernel stays as it is. No hardware change.
BDEF4 and SDEF are not supported (the model has none).

| the pairs' launch (motion at 25 s) | added cycles |
|---|---|
| pairs in the model's order, 4 numbers at a time | 56,448 |
| pairs of the same two bones side by side (64 different ones) | 49,536 |
| and 8 numbers at a time, a whole cache line of each matrix (`kernel_mix`) | 41,328 |

With the display's reads, 0 mismatches against the bit-exact model:

| frame | host blends | GPU blends |
|---|---|---|
| motion at 10 s | 739,344 = 85.2 | 780,672 = 80.7 frames/s |
| motion at 25 s | 738,912 = 85.3 | 780,240 = 80.7 |
| motion at 85 s | 628,464 = 100.2 | 671,088 = 93.9 |

The host sends 125 matrices a frame instead of 355, 8,000 bytes instead of 22,720, and no longer blends. The FP32 lanes' 18-bit numbers move a vertex by at most 0.005 pixels
in these three frames. Most of the cost left is the cache: a line that is about to be overwritten whole is still read from SDRAM first.

On the placed netlist (gowin_p1, Gowin's cell models, no delays) with `TRIS=96`: all 244 pairs, then 224 vertices (133 with a blended matrix, 77 different ones), 69 records and the
picture, for the motion at 10 s and at 25 s: 0 mismatches in the 3,904 numbers of the matrices, the records and the pixels. 74,256 cycles for the launches; the sources with the display
running took 76,560 at 25 s. run_frame.py now compares the blended matrices themselves in every run with GPUMIX=1; a kernel with a wrong weight gives 3,280 mismatches there.
The whole frame has not been run on the netlist, and the kernel has not been run on the board.

## 37. One texture request at a time: 967 logic cells less, no slower (2026-12-24)

Which parts are poor value for their logic? One taken out at a time: Gowin's synthesis against p1's sources (15,448; numbers move by some hundreds between near-identical designs),
and the frame of the motion at 25 s (36), display off, 746,112 cycles. All with 0 mismatches.

| taken out | logic | cycles |
|---|---|---|
| **texture requests at once: 1 instead of 3** | **-1,105** | **-0.3%** |
| texture requests at once: 2 instead of 3 | -554 | -0.04% |
| textures always 256 x 256 | -542 | 0 |
| instructions the four programs in use do not need (MULHU, LDC, LDC.F) | -279 | 0 |
| quads waiting for a warp: 2 instead of 4 | -220 | +0.06% |
| MEMQ (EXEC asks the data memory directly) | -442 | +0.8% |
| hit queue of 16 instead of 32 | -159 | +1.3% |
| IPF (the instruction after the next one is fetched too) | -578 | +1.6% |
| the shared memory's second answer a cycle (PAR = 1) | -439 | +5.5% |
| both second answers (PAR = 0) | -844 | +9.5% |
| ISSP (the same warp issues while it can) | -391 | +12.6% |
| ERD (memories read with the address being picked) | -278 | +13.1% |
| MPW (a warp's memory operations overlap) | -358 | +19.7% |

Upper bounds from synthesis alone, on top of one texture request: float-to-integer converters in 2 lanes instead of 4: -84; FRCP in 2 lanes: -120 and a BSRAM. Not worth it.
The savings do not add up: one texture request, no MULHU / LDC and 2 waiting quads together gave -938, less than the first alone.

Taken: only the first (`TEXQ` in gpu.sv, 1; 2 and 3 still work). It costs no function. In section 31 three requests were worth 3.5%; with `gtexi` they no longer are.

It missed the clock at first (build t1: 61.53 MHz, 31 endpoints), on paths that do not touch it; p1 had 0.084 ns to spare. Three paths are shorter now, with the same cycles:

- the write-port reservations are worked out for each warp's next instruction and then picked, not from the picked instruction;
- the pixel's x and y are turned into floats a cycle ahead, into registers;
- a load into the F file looks at the port's reservation, not at what the FP unit delivers.

**Placed** (build t2): **63.66 MHz**, no setup or hold violation, worst slack 0.166 ns, Logic **14,582 (71%**, p1: 15,549), registers 6,386, BSRAM 43, DSP 16.
`sim/check.sh` 16 of 16; on the placed netlist `nsmall` and the motion at 25 s with TRIS=96: 0 mismatches. With the display's reads:

| frame | p1 | t2 | frames/s |
|---|---|---|---|
| motion at 10 s | 780,672 | 773,616 | 81.4 |
| motion at 25 s | 780,240 | 778,080 | 81.0 |
| motion at 85 s | 671,088 | 670,656 | 93.9 |
| still pose, 0 degrees | 629,184 | 623,424 | 101.1 |

## 38. Toon light, outline and a shadow on the floor, in ordinary shader programs (2026-12-24)

Everything is done by the programs; the hardware only carries one more number per vertex (`LIT` = 1: 12 constants a triangle instead of 9, records of 32 words, all of them used):
**+162 logic cells, no registers, BSRAM or DSP** (build l1 of this day, not section 28's: 63.015 MHz, no violation, slack 0.004 ns; Logic 14,744, 72%).

    SHADER=gtoon [OUTLINE=1.0] [SHADOW=1] [HANDS=0] python3 syn/host/run_frame.py

- **Light** (`kernel_f(light=)`): the normal goes through rows 0, 1 and 3 of the vertex's matrix. These are a rotation times one factor a row, so no further matrix is needed;
  N . L goes to word 3 of the vertex, which was free. `gtoon` interpolates it as a fourth plane, compares it with a threshold and takes 1/4 off the texel, 1/8 more off green and blue (19 instructions, `gtexi` 8).
  The normals come from the PMX file (model1052.h has none).
- **Outline**: a second pass over the vertices, moved along the normal by a constant width on the screen (same two rows), drawing only the triangles seen from behind (`kernel_p(cull=)`), in one dark texel.
- **Shadow**: a third pass with matrices that flatten the model onto y = 0 along the light, in another texel; needs its own blended matrices.
- A pass's y table starts at a multiple of 8 records (base3): empty records in between. Without it most of the shadow was missing.

Early Z and the outline (motion at 25 s; quads the outline adds to the warps): 5,518; drawn after everything else: 5,531 (no gain, it is behind the body anyway);
moved back by 8 of 65,536 in depth: **2,392**, and the dots where the cloth's lining lies on the cloth are gone. Taken.
The eyes, the teeth and the linings (a second copy of the cloth) have neither outline nor shadow; HANDS=0 leaves out the hands too (2,092 of 4,784 triangles).

Display off, 63 MHz, all with 0 mismatches:

| motion at 25 s | geometry | drawing | sum | frames/s |
|---|---|---|---|---|
| gtexi | 389,328 | 354,624 | 743,952 | 84.7 |
| toon | 449,664 | 517,056 | 966,720 | 65.2 |
| toon, outline | 774,528 | 606,192 | 1,380,720 | 45.6 |
| toon, outline, HANDS=0 | 611,664 | 572,928 | 1,184,592 | 53.2 |
| toon, outline, shadow | 1,125,168 | 637,296 | 1,762,464 | 35.7 |
| toon, outline, shadow, HANDS=0 | 806,496 | 599,136 | 1,405,632 | 44.8 |

Where the last one's cycles go (`XPX=-DMON`, tools/mon.py: now one column a stage, and a line every 8,192 cycles):

| | pairs (twice) | vertices | setup | outline v / s | shadow v / s | drawing |
|---|---|---|---|---|---|---|
| cycles | 85,982 | 199,752 | 206,253 | 83,462 / 78,346 | 73,420 / 77,978 | 598,408 |
| warps running, of 4 | 3.82 | 3.91 | 3.71 | 3.92 / 3.74 | 3.92 / 3.74 | 2.98 |
| an instruction issued | 16.6% | 63.2% | 62.6% | 64.6 / 70.9% | 57.1 / 71.2% | 63.5% |
| FP lanes | 7.1% | 34.7% | 27.7% | 33.6 / 28.5% | 26.5 / 28.7% | 26.7% |
| SDRAM | 50.7% | 40.7% | 76.5% | 41.1 / 78.8% | 46.1 / 79.0% | 53.4% |

Drawing: 79,948 lanes went to the warps, 42.6% wrote a pixel, 34.1% were outside the triangle, 23.3% behind. Of 40,777 covered quads early Z dropped 20,790.

## 39. One program for a vertex, its outline and its shadow (2026-12-24)

Section 38 went over the vertices three times. Now one program (`kernel_f(union=)`) loads the vertex and its matrix once and writes 8 words: x, y, depth, light;
how far the outline's vertex moves (two bytes); the shadow's x, y, depth. The shadow is a linear map of the point, so it is worked out from the vertex's own x, y, w
before the division (14 numbers for the frame, `shadow_numbers`): no matrices of its own, no second blending. Three setup programs read their part (`part=`);
outline and shadow have one texel, so only the depth has a plane (`flat=`). Shader programs only, no logic. `UNION=0`: section 38's passes.

- 8 words a vertex: only 512 fit into the vertex memory, but 965 were needed at a time in the model's order. **The vertices now go along the mesh** (`mesh_order`, reverse
  Cuthill-McKee, worked out once a model by the host; `MESH=0/1`), the triangles after them: **229**. By itself this changes nothing (805,920 cycles).
- Of 5,036 vertices 2,636 need an outline or a shadow; the others get section 38's body program (runs of 16 vertices).
- Before a stretch without outline the triangle list is filled up to a multiple of 8, or the last few triangles hold on to old vertices.

HANDS=0, display off, all with 0 mismatches:

| | geometry | drawing | sum | frames/s |
|---|---|---|---|---|
| 25 s, three passes | 806,496 | 599,136 | 1,405,632 | 44.8 |
| **25 s, one program** | **692,016** | 610,944 | **1,302,960** | **48.4** |
| 85 s, one program | 692,016 | 414,816 | 1,106,832 | 56.9 |
| 25 s, with the hands, three passes | 1,125,168 | 637,296 | 1,762,464 | 35.7 |
| 25 s, with the hands, one program | 900,816 | 648,672 | 1,549,488 | 40.7 |

Pairs 85,982 -> 42,665, vertices 356,634 -> 270,354, setup 362,577 -> 377,421 (more, smaller launches).

Tried, not taken: a thread keeps its matrix when its next group of 4 vertices has the same ones: only 33% of the groups do; 806,496 -> 835,152.

### Higher resolution: bands or tiles (counted, not built)

How often a record is fetched, all three passes of the frame at 25 s (3,814 records on the screen), by the shape of the piece in BSRAM:

| | 640 x 8 (twice the BSRAM) | 640 x 4 | 320 x 8 | 160 x 16 | 80 x 32 | 64 x 40 |
|---|---|---|---|---|---|---|
| 640 x 240 | 5,999 | 8,950 | 6,675 | 5,104 | 4,867 | **4,527** |
| 640 x 480 | 8,950 | 14,844 | 10,103 | 6,911 | 5,791 | **5,543** |

Today, 320 x 240 in bands of 320 x **12** (section 33; earlier versions of this text said 8): 5,052 at 25 s, 5,268 at 85 s.

Tiles of 64 x 64 need no further BSRAM: colour and Z are in four banks of 1,024 words, of which a band of 320 x 12 uses 960 and a tile all. Record visits, 25 s / 85 s:
3,829 / 4,133 (320 x 240), 4,349 / 4,449 (640 x 240), 4,939 / 4,972 (640 x 480). So at 320 x 240 tiles save 22 to 24% of the visits, and 640 x 240 has 14 to 16% fewer than 320 x 240 today.

What tiles would take in logic (an estimate from the sources, **not synthesized**), logic cells:

| | |
|---|---|
| the walk in two directions, a tile's x and y | + 30 |
| the y table word: first and last tile in x and y (4 x 4 bits) and the depth class, instead of lines; the setup kernel works them out | - 20 to 0 |
| the triangle's box clipped to the tile in x too | + 40 to 60 |
| the pixel's place in the bank: joined bits instead of 160 r + x / 2 | - 20 to - 10 |
| the write-out in pieces of 64 pixels, x in its address | + 20 to 30 |
| 640 wide: line distance in the frame, scan-out of 640 pixels | + 40 to 80 |
| together | about + 100 to 200 (0.5 to 1% of the chip) |

Not in it: the setup kernel gets about 12 instructions a pair longer, writing a line in 5 or 10 pieces costs about 10 SDRAM cycles more each (some 10,000 to 25,000 cycles a frame),
and twice the pixels are nearly twice the drawing: the shader's length decides (section 40), not the visits.

Section 38's passes ran on the placed netlist too (build l1, 96 triangles of the frame at 25 s, all three passes): 0 mismatches in matrices, records and pixels.
The merged program of section 39 ran on the same placed netlist (the same 96 triangles): 0 mismatches as well.

## 40. Shadows of the model on itself (2026-12-24)

`SELF=1` with section 39's options: ordinary instructions, first on the build of section 38 (commit 3c53076); then two small changes to the circuit made the pixel shader shorter.

1. The points are seen from the light, without perspective: a linear map of the vertex's x, y, w (`kernel_l`, 12 numbers a frame, `self_numbers`), only for the vertices of
   triangles that cast a shadow. Triangles turned away from the light are left out (1,372 -> 705 at 25 s; one texel of the two frames differs).
2. They are drawn like a frame of their own, 52 x 56 pixels, with a shader of 3 instructions whose colour is the depth (`gdepth`).
3. `kernel_copy` puts that map into an unused part of the model's texture (184, 132), in the texture's order.
4. The pixel shader (`gself`, 47 instructions at first, now 39; `gtoon` 19) goes back from X, Y and the depth to the light's view (12 numbers a frame), looks the map up and compares.
   So a triangle needs no more planes. The map is turned about the light so that its x does not depend on Y (two instructions less).

52 x 56 is enough at 320 x 240: in a floating-point sketch 64 x 64 and 256 x 256 look the same. The margin is 1.5 texels and 0.15 units: with 1 texel 78 pixels of the frame at
85 s were dark by mistake (stripes on the hair), with 1.5 42; shadows next to what casts them get lost instead (348 -> 377 pixels).

Display off, HANDS=0, all with 0 mismatches (map, records, pixels):

| | geometry | map drawn | map copied, shader changed | drawing | sum | frames/s |
|---|---|---|---|---|---|---|
| 25 s, without | 692,016 | - | - | 610,944 | 1,302,960 | 48.4 |
| 25 s, programs only | 851,712 | 95,568 | 71,328 | 1,512,816 | 2,534,400 | 24.9 |
| 25 s, **constants of the frame** | 851,712 | 95,568 | 67,520 | 1,273,056 | 2,290,832 | **27.5** |
| 25 s, `EXT=1` | 1,143,312 | 94,272 | 57,104 | 1,034,880 | 2,332,544 | 27.0 |
| 85 s, programs only | 851,712 | 91,104 | 71,184 | 791,088 | 1,808,064 | 34.8 |
| 85 s, **constants of the frame** | 851,712 | 91,104 | 67,376 | 690,144 | 1,703,312 | **37.0** |
| 85 s, `EXT=1` | 1,143,312 | 89,952 | 57,104 | 661,488 | 1,954,832 | 32.2 |

(The sum is from the first launch to the last pixel, with the register writes in between.) While drawing no warp is free 78% of the time: the shader's length decides.

The two changes (constants have numbers 0 .. 31 now: FMA, FMAC, FMAI bits 10:7 and 4; a slot is 32 words, the block RAM was half empty):

- **Constants of the frame** (the default): with CTRL bit 4 = 0 the numbers 16 .. 31 are the same words for every triangle. Host register 12 writes them one after the other
  (a write to CTRL starts at 16 again) while nothing is drawn. A product and a sum with them are one instruction: 47 -> 39.
- **Three planes more a triangle** (`EXT=1`, CTRL bit 4 = 1): the raster unit reads 56 words a pair instead of 32; the record after the pair's, whose y word has no lines, holds the
  planes 16 .. 24. Here: the texel in the map and the depth from the light, which the one vertex program works out as well (words 8 .. 10, 12 a vertex, 336 in the ring). The pixel shader
  has 29 instructions, but the setup is 34% longer (SDRAM busy 78% of it), so it loses here; it should pay with few, large triangles (not measured).
  Such a launch does one iteration a thread: with two, 16 threads need more than dmem_sd's 128 slots and wait for ever.

Gowin, both in: Logic 14,509 (section 38's build 14,744: the constants' address needs no adder any more), registers 6,394, BSRAM 43, DSP 16, 63.246 MHz, 0 violations.

**A bug found on the way** (dmem_sd.sv, in all builds since the early answer of shared-memory reads, l1 included): a load whose slot was filled in just the cycle of its first look was
answered with the word of the next pick's address, another lane's. About one load a frame; here one record of 8,473 had another vertex. Such a load looks again now, a cycle later; a
simulation check compares the address of every answer.

- Tried, not taken: skipping the look-up for outline and floor pixels (their light plane is 0) with a branch: drawing 4% slower.
- The F registers do not keep the low 6 bits of a word (FP32-18), so `kernel_copy` moves the map through integer registers. With LDR.F / STR.F every other texel was up to 63 too near.

## 41. The shade in one instruction (2026-12-24)

The pixel shaders worked out the darker colour with 7 ordinary instructions (two shifts, two masks, an addition, a product, a subtraction) and one more for the light's sign. Now `SHADE rd, rs, rt`
(sub-op 12): rt < 0: the RGB565 colour rs less 1/4 of red and 1/4 + 1/8 of green and of blue; else rs. The amounts are fixed in the circuit (`TOON_K` in run_raster.py is the model's copy).
Instructions a quad: `gtoon` 19 -> 12, `gself` 39 -> 31, `gselfx` 29 -> 21.

Display off, HANDS=0, SELF=1, 0 mismatches (map, records, pixels):

| | geometry | drawing | sum | frames/s |
|---|---|---|---|---|
| 25 s, before | 851,712 | 1,273,056 | 2,290,832 | 27.5 |
| 25 s, SHADE | 851,712 | 1,134,816 | 2,146,176 | **29.4** |
| 85 s, before | 851,712 | 690,144 | 1,703,312 | 37.0 |
| 85 s, SHADE | 851,712 | 632,544 | 1,639,296 | **38.4** |

Without SELF (`gtoon`, outline, shadow on the floor): 25 s 1,302,960 -> 1,187,904 (48.4 -> 53.0), 85 s 1,062,912 (56.9 -> 59.3).

Gowin: Logic 14,743 (+234), registers 6,394, BSRAM 43, DSP 16, 63.039 MHz, 0 violations, 0.010 ns left. The longest path is the choice of the next instruction (ibuf -> ibuf), not SHADE.

What else the circuit could do, compared on a cycle model of the core with an endless supply of quads (cycles a quad, `gtoon` / a mix with `gself`; the order of the instructions searched anew for each):

| | cycles a quad | |
|---|---|---|
| section 40's core | 19.3 / 35.8 | |
| SHADE | 13.3 / 29.8 | taken |
| 6 warps | 17.9 / 33.7 | did not finish routing before |
| an FP and an integer instruction of two warps at once | 18.1 / 35.4 | the instruction buffers run empty |
| the same, two instructions a look-up | 17.9 / 31.4 | cost not known, surely large |
| FP results a cycle earlier | 18.5 / 36.0 | |

The kernels wait for memory, not for the lanes: with a product and a sum of registers in one instruction (timing only, the numbers were wrong) they took 3.5% less. Records of half the size for the
outline and the shadow on the floor, which need the depth's plane only, would take 53,000 cycles off the setup (timing only, not built).

**A second race in dmem_sd.sv** (found by the shader compiler's search for other orders of instructions): with PAIRS a thread has two slots, but the setup programs of the outline and the floor's shadow load
from the first one only. Loads wait until their slot is filled, stores do not, so a store into the second slot could come before its filling and be written over by the list's entry. With one such order
9 stores a frame came too early and 4 words of a record were wrong; none with this section's programs. Now a load waits for both slots of the pair (geometry 851,712 -> 856,032 cycles, 0.5% more), and a
simulation check reports a store that comes too early.
The two frames with SELF: 2,150,496 (29.3 frames a second) and 1,643,616 (38.3), 0 mismatches.

Gowin with it: Logic 14,854, registers 6,393, BSRAM 43, DSP 16, 64.945 MHz, 0 violations, 0.475 ns left (the placement differs: the choice of the next instruction is not the longest path here).

## 42. Three bugs, what a frame does not need, and sites for the block RAMs (2026-12-24)

**Bugs in the core and its data memory** (GitHub issues 11 to 13, found by the shader compiler's work; no program of the frames so far met the first two). `sim/hangs/run_hangs.py` runs the three
small programs of the issues; each failed before and passes now (`sim/check.sh hangs`).

- 11: a warp's count of FP instructions in flight had 3 bits. 8 products in a row made it 0, and an instruction that should wait for them read an old register. It has 4 bits now; the
  comparison of the wait field still sees 3 (4 and more are 4 .. 7), so the issue path is as long as before.
- 12: the lane answered last was never chosen while the data memory was idle: a launch of 1 thread stopped at its first load. Now it is chosen when no other lane asks. (Chosen like the others, it
  was asked again and again while its result had no place to go: 1.2% more cycles for vertices and setup.)
- 13: the data memory answers in order, so a load of a slot 128 ahead of the oldest one in use waited for ever, and with it everybody else, the warp that had to finish that slot included. A warp whose
  last slot is 65 or more ahead (in steps of 32) now issues no memory instruction until the others are nearer (`SMH`). No slower: 686,960 cycles for vertices and setup without, 687,680 with it.

**`BRp`: may the whole warp skip this?** `CMP rs, rt` now sets the free p bit when rs != rt and rs is negative in all four threads. A program can leave out work none of its threads needs with
`CMP rs, %threadIdx; BRp`. The setup program of the shader compiler skips a group of 4 pairs that are turned away, off the screen or without a pixel's centre in their box. That is how bug 13 came up in
a real frame: warps that skip get ahead of the others.

**Bands nobody needs.** The render command takes the number of the last band (bits 20:16, 0: all). The shadow map uses 5 of the 20 bands; the others were cleared and written to SDRAM for nothing.

| compiled programs, `CULL=1`, display off | 25 s | 85 s |
|---|---|---|
| before | 1,323,840 (47.6) | 1,178,256 (53.5) |
| bands left out | 1,278,192 (49.3) | 1,132,032 (55.7) |
| and groups of empty pairs skipped | 1,249,392 (50.4) | 1,112,592 (56.6) |

All with 0 mismatches. Skipping gives less than the 5 to 6% estimated: a group is left out only if all 4 pairs are empty, and the others pay for the question.

**Less logic.** The two TMDS encoders with 260 LUTs became two block RAMs (`src/tmds_tab.sv`, written by `syn/gen_tmds_tab.py`; the symbols of 840,010 lines are the same), and the quad queue has 2 entries
instead of 4. Not taken: `MEMQ=0` (about 280 less, 0.8% more cycles).

**Sites for the block RAMs and multipliers.** `syn/gowin/place/` (after the 138K board's scripts) reads a placed build of Gowin's, searches a placement of all cells by simulated annealing in a minute
(wire length 28% shorter than Gowin's own in its measure) and writes the sites of the block RAMs and multipliers to `syn/gowin/sites.cst`. `RTL=1 syn/gowin/run.sh` uses them (`SITES=0`: not); everything else
stays with Gowin's placer. On section 41's circuit that took the routing from 4:02 to 1:39 and the slack from 0.475 to 0.556 ns. With every cell held in a window of +- 1 tile the router did not end.

Gowin's figures of this section's circuit, all with 0 violations at 63 MHz (clk_gpu):

| | Logic | routing | slack |
|---|---|---|---|
| section 41 | 14,854 | 4:02 | 0.475 ns |
| now, no sites | 14,523 (71%) | 4:06 | 0.056 ns |
| now, with sites found on a build shortly before | 14,522 (71%) | 1:05 | 0.027 ns |
| now, with sites found on this circuit (`sites.cst`) | 14,522 (71%) | 1:02 | 0.055 ns (63.221 MHz) |

Registers 6,384, BSRAM 45 of 46, CLS 85%. So the sites make the routing faster, but not the clock: the slack is as thin as in section 41's first build. The longest path goes from the instruction in EXEC to the
FP lanes' exponent difference. The synthesis gives the same result for the same sources, but small changes elsewhere move it by up to 300 cells (14,413 to 14,726 for three ways to write the fixes).
Not simulated on the placed netlist.
