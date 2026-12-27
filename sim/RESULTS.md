# Warp experiment (feat/warps), 2026-12-19

> **記録**: これは 2026-12-19 の時点の作業記録で、今の回路とは違います。今の構成は [architecture.md](../docs/architecture.md) を参照してください。


Config: THREADS_PER_BLOCK=4. Data memory answers after LAT cycles; program memory at once.
Tests: matadd (8 threads = 2 blocks), 4x4 matmul (16 threads = 4 blocks). All runs: errors=0.

## Cycles

| build | matadd L0 | matadd L16 | matmul L0 | matmul L16 |
|---|---|---|---|---|
| 1 core, 1 warp (= original) | 304 | 400 | 2910 | 3486 |
| 1 core, 2 warps | 159 | 227 | 1462 | 1771 |
| 2 cores, 1 warp | 159 | 227 | 1462 | 1771 |

Core 0, matmul L16: cycles where every warp was stuck on memory: 792 of 3486 (1 warp) vs 34 of 1771 (2 warps).
ALU busy cycles: 268 in both (7.7% -> 15.1% of the run).

## Synthesis (yowasp-yosys 0.72, synth_gowin -family gw2a, before place & route, memories external)

| build | LUT4 | ALU cells | LUT+ALU | FF | MULT9X9 | BSRAM |
|---|---|---|---|---|---|---|
| 1 core, 1 warp | 2767 | 484 | 3251 | 1204 | 4 | 0 |
| 1 core, 2 warps | 6206 | 535 | 6741 | 2221 | 4 | 0 |
| 2 cores, 1 warp | 6132 | 953 | 7085 | 2251 | 8 | 0 |

Register files stay in flip-flops, so most of the per-warp cost is registers and their read muxes.

Run: `sh sim/run.sh <NUM_CORES> <WARPS_PER_CORE>` (needs yowasp-yosys and iverilog).

# Pipeline experiment (feat/pipeline), 2026-12-19

`PIPELINE=1` uses `src/core_pipe.sv`: a 4-stage barrel pipeline (ISSUE, READ, EXEC, WB)
shared by all warps. Each warp has at most one instruction in flight and issue rotates
between warps, so back-to-back instructions are always from different warps: no
forwarding and no stall logic. Each warp prefetches PC+1. LDR/STR park the warp at the
LSUs. BSRAM stays unused (reserved for caches / shared textures).

4x4 matmul cycles (all runs errors=0; matadd also correct at every latency):

| build | prog ch | matmul L0 | matmul L16 | Fmax (nextpnr) | time L0 | LUT+ALU | FF | MULT9X9 |
|---|---|---|---|---|---|---|---|---|
| 1 core 1 warp (original) | 1 | 2910 | 3486 | 76.5 MHz | 38.0 us | 3251 | 1204 | 4 |
| 1 core 2 warps (no pipeline) | 1 | 1462 | 1771 | 56.5 MHz | 25.9 us | 6741 | 2221 | 4 |
| pipeline, 2 warps | 1 | 1140 | 1355 | 65.2 MHz | 17.5 us | 6372 | 2153 | 4 |
| pipeline, 4 warps | 1 | 1136 | 1308 | 51.4 MHz | 22.1 us | 12302 | 3982 | 4 |
| pipeline, 4 warps | 4 | 429 | 992 | 51.5 MHz | 8.3 us | 13434 | 4024 | 4 |

- With one program-memory channel the controller hands out one instruction about every
  4 cycles, so 4 warps cannot issue faster than 2. Instruction fetch is the bottleneck.
- Fmax comes from nextpnr-himbaechel (GW2AR-LV18QN88C8/I7) on `syn/fpga_top.sv`, which wraps
  the gpu with a small ROM / RAM; resource counts are the bare gpu from synth_gowin.
- Fmax falls as warps are added: the register-read mux across warps gets wider.

Run: `sh sim/run.sh 1 4 1 4` and `sh syn/run.sh 1 4 1 4` (cores, warps, pipeline, program channels).

# Instruction cache (feat/icache), 2026-12-19

`ICACHE=1` (with `PIPELINE=1`): the per-warp fetchers are replaced by one shared,
direct-mapped instruction cache: 64 lines x (2-bit tag + 16-bit word), one lookup per
cycle round-robin between warps, synchronous read. A miss refills one word through
program port 0 while other warps keep hitting. One program-memory channel, as before.
Yosys mapped the cache to LUT RAM: 20 RAM16SDP4 (3% of the chip's 648). BSRAM: 0.
Both test programs fit in 64 words, so after the first misses every fetch hits.

4x4 matmul (all runs errors=0; matadd also correct at L0..L16):

| build | matmul L0 | matmul L16 | Fmax | time L0 | LUT+ALU | FF | LUT RAM | BSRAM |
|---|---|---|---|---|---|---|---|---|
| pipeline, 2 warps | 1140 | 1355 | 65.2 MHz | 17.5 us | 6372 | 2153 | 0 | 0 |
| pipeline, 2 warps + icache | 749 | 1085 | 64.9 MHz | 11.5 us | 6517 | 2204 | 20 | 0 |
| pipeline, 4 warps | 1136 | 1308 | 51.4 MHz | 22.1 us | 12302 | 3982 | 0 | 0 |
| pipeline, 4 warps + icache | 445 | 1054 | 54.1 MHz | 8.2 us | 13039 | 3965 | 20 | 0 |

With the cache, 4 warps issue 268 instructions in 445 cycles (0.60 per cycle), close to
the 4-channel run (429). At L16 the 4 data-memory channels shared by 16 LSUs become the limit.

Run: `sh sim/run.sh 1 4 1 1 1` and `sh syn/run.sh 1 4 1 1 1`.

## Correction to the Fmax figures above (2026-12-19)

Some nextpnr runs above were cut off during routing, and the figure quoted was the
estimate printed after placement. nextpnr prints Fmax twice; the second (after routing)
is the real one. Re-run to completion:

| build | Fmax quoted above | Fmax after routing | time L0 (matmul) |
|---|---|---|---|
| pipeline, 2 warps + icache | 64.9 MHz | 64.3 MHz | 11.7 us |
| pipeline, 4 warps | 51.4 MHz | 57.7 MHz | 19.7 us |
| pipeline, 4 warps, 4 program channels | 51.5 MHz | 59.2 MHz | 7.2 us |
| pipeline, 4 warps + icache | 54.1 MHz | 58.8 MHz | 7.6 us |

The original, 2-warp, and pipeline 2-warp rows were already after routing.

# 16-bit data, 32 registers (feat/wide-regs), 2026-12-19

`WIDE=1` (with `PIPELINE=1`, `DATA_MEM_DATA_BITS=16`, `PROGRAM_MEM_DATA_BITS=32`) uses
`src/core_pipe_wide.sv`:

- Registers and data words are 16 bits. 32 registers per thread: R0-R28 general,
  R29 %blockIdx, R30 %blockDim, R31 %threadIdx (read-only, as R13-R15 were).
- Register files are in LUT RAM (`src/regfile_lutram.sv`, `ram_style = "distributed"`),
  one 32x16 file per thread per warp, two read ports. LUT RAM has no reset, so kernels
  must write a register before reading it. BSRAM is not used for registers.
- Instructions grow to 32 bits so 5-bit register fields fit:
  `op[31:28] rd[27:23] rs[22:18] rt[17:13]`, `CONST rd, imm16[15:0]`,
  `BRnzp nzp[27:25] target[7:0]`. Opcodes are unchanged. `sim/asm.py` assembles it.
- ALU is 16 bits (MUL uses MULT18X18, DIV is still single-cycle), CMP keeps the original
  flag behaviour. LSU takes a width parameter; addresses are the low 8 bits of rs.
- The instruction cache lines are now 34 bits, and yosys put the cache in one BSRAM
  (SDPX9B). That is a cache, which fits the "BSRAM for caches" rule; it can be forced to
  LUT RAM (about 36 RAM16SDP4) if BSRAM should stay at 0.

Test kernels: `sim/matadd_wide.s` and `sim/matmul4_wide.s` (matmul uses R16-R28), with
values large enough that results exceed 255. All runs correct at latencies 0-16; cycle
counts are identical to the 8-bit icache build.

Placed on GW2AR-LV18QN88C8/I7 (nextpnr, after routing). Matmul at latency 0.

2 warps, harness with a real 64-word data RAM:

| build | cycles | Fmax | time | LUT4 | ALU | DFF | LUT RAM | BSRAM | multipliers |
|---|---|---|---|---|---|---|---|---|---|
| 8-bit icache | 749 | 64.3 MHz | 11.7 us | 10205 | 634 | 2770 | 20 | 0 | 4x 9x9 |
| 16-bit, 32 regs | 749 | 81.0 MHz | 9.2 us | 14542 | 1986 | 3727 | 128 | 1 | 4x 18x18 |

4 warps: the 16-bit build with the real-RAM harness does not fit (needs 20076 of 20736
LUT4, placement fails). The harness RAM alone is about 6k LUT4 at 16 bits, so both 4-warp
builds were placed with `LIGHT=1`, where the data memory answers with a hash of the address:

| build | cycles | Fmax | time | LUT4 | ALU | DFF | LUT RAM | BSRAM | multipliers |
|---|---|---|---|---|---|---|---|---|---|
| 8-bit icache | 445 | 56.7 MHz | 7.8 us | 12514 | 734 | 4095 | 20 | 0 | 4x 9x9 |
| 16-bit, 32 regs | 445 | 80.2 MHz | 5.5 us | 13861 | 2126 | 4901 | 256 | 1 | 4x 18x18 |

Moving the registers out of flip-flops removed the wide read mux across warps, which is
why Fmax went up even though the datapath doubled. The 16-bit single-cycle divider is
most of the ALU growth.

Run: `sh sim/run.sh 1 4 1 1 1 1` and `LIGHT=1 sh syn/run.sh 1 4 1 1 1 1`.

# FP16 and FP32-18 (feat/fp, on feat/wide-regs), 2026-12-19

`FP_LANES=2` (with `WIDE=1`) adds an FP unit to `core_pipe_wide.sv`.

- Formats: IEEE FP16, and FP32-18: the FP32 bit layout with only the top 17 fraction
  bits used (low 6 ignored on input, written as 0). With the hidden bit that is an 18-bit
  significand, so one 18x18 multiplier does an FP32-18 multiply.
- One datapath (`src/fpu32r.sv`, `alu32f`): 8-bit exponent, 18-bit significand. FP16 goes
  through it with its exponent rebiased and its significand padded, and is rounded once at
  its own position, so FP16 results are exact IEEE results (apart from subnormals, below).
  Round to nearest even. Subnormal inputs and results are flushed to zero. NaN results are
  the canonical quiet NaN. Two stages: unpack / align / multiply, then normalize / round.
- `src/fp_exec.sv`: 2 lanes of `alu32f` take a warp's 4 threads in 2 passes. The core hands
  an FP instruction over in EXEC like LDR / STR (the warp waits) and the 4 results are
  written back together 3 cycles later. An FP instruction does not issue in the cycle after
  another one, so the unit takes one FP instruction every 2 cycles.
- FP32-18 values live in a register pair {R(n+1), R(n)}, n even. `src/regfile_pair.sv`
  splits each register file into an even and an odd bank, so a pair reads and writes in one
  go with the same LUT RAM as before (16 RAM16SDP4 per thread per warp, 256 for 4 warps).
- Instructions (32-bit ISA, format bit f = ins[12]: 0 FP16, 1 FP32-18):
  `0xA FADD rd, rs, rt`, `0xB FSUB`, `0xC FMUL`, `0xD FCMP rs, rt` (sets NZP as CMP does),
  `0xE FCVT rd, rs, k` with k = ins[11:10]: 0 int16 -> float, 1 float -> int16 (toward zero,
  saturating), 2 float -> the other format.

## Correctness

Exact reference: Python Fractions, rounded once (`sim/fpu/check.py`). All runs: 0 mismatches.

| test | vectors |
|---|---|
| `alu32f` FP16 + FP32-18, all ops incl. conversions and integer ops | 20,000 |
| `alu32f` FP16 only (`HAS32=0`), truncating variant, one-stage variant | 20,000 each |
| `alu16f` FP16 with subnormals (`DENORM=1`), also against numpy.float16 (IEEE) | 20,000 (11,046 vs numpy, 0 differ) |
| `fp_exec` with 1, 2, 4 lanes, one instruction per pass slot | 4,000 x 4 threads |
| whole GPU, 4 warps x 4 threads, kernel using every FP op in both formats (`sim/fp/run_fp.py`) | 160 words, latency 0 / 4 / 16 |

Accuracy of one operation: FP16 relative error <= 4.9e-4 (2^-11), FP32-18 <= 3.8e-6 (2^-18).
Dropping the 6 low bits of a real FP32 input costs up to 7.5e-6. Flushing subnormals
changes the result only when an input or the result is below 6.1e-5 (FP16) / 1.2e-38 (FP32).

## Speed (cycles, 1 core, latency 0)

| kernel | 1 FP lane | 2 FP lanes | 4 FP lanes |
|---|---|---|---|
| y = y*x + x, 8 times, FP16 (64 FP instructions) | 352 | 230 | 208 |
| same in FP32-18 | 413* | 288 | 270* |
| mixed kernel (loads, stores, conversions) | 537* | 484 | 488* |

(*) measured on the earlier 8-bit-ISA build of the same unit; 2-lane rows are on the wide core.
With 2 warps instead of 4: 346 (FP16) and 442 (FP32-18) cycles.

## One lane ALU (yosys synth_gowin, before place & route)

| build | LUT | ALU | FF* | MULT18X18 |
|---|---|---|---|---|
| int16 only (ADD SUB MUL DIV CMP) | 204 | 408 | 19 | 1 |
| FP16, subnormals flushed | 736 | 597 | 105 | 1 |
| FP16 with IEEE subnormals | 882 | 618 | 105 | 1 |
| FP16 + FP32-18 (shared datapath) | 1168 | 766 | 161 | 1 |
| `fp_exec`, 2 lanes, FP only (operand buffer included) | 2927 | 716 | 683 | 2 |

(*) without the 74 harness flip-flops. Subnormal support costs about 170 LUT per lane.

## Whole GPU on GW2AR-LV18QN88C8/I7 (nextpnr, after routing), 1 core, icache, wide core

4 warps with `LIGHT=1` (data memory is a hash, as in the wide-regs runs); 2 warps with the
real 64-word data RAM.

| build | Fmax | LUT4 | ALU | DFF | LUT RAM | BSRAM | MULT18X18 |
|---|---|---|---|---|---|---|---|
| 4 warps, integer only | 96.5 MHz | 13967 (67%) | 2126 | 4901 | 256 | 1 | 4 |
| 4 warps + 2 FP lanes, FP16 + FP32-18 | 82.3 MHz | 17659 (85%) | 3002 | 5746 | 256 | 1 | 6 |
| 4 warps + 2 FP lanes, FP16 + FP32-18, no DIV | does not place | 18660 (90%) | 1340 | | | | |
| 4 warps + 2 FP lanes, FP16 only, no DIV | 61.4 MHz | 16737 (80%) | 1122 | 5368 | 256 | 1 | 6 |
| 4 warps, integer only, no DIV | 67.7 MHz | 14953 (72%) | 462 | 4901 | 256 | 1 | 4 |
| 2 warps + 2 FP lanes, real RAM | 79.2 MHz | 18114 (87%) | 2830 | 4568 | 128 | 1 | 6 |
| 2 warps + 2 FP lanes, real RAM, no DIV | 59.7 MHz | 17452 (84%) | 1170 | 4568 | 128 | 1 | 6 |

- The 2 FP lanes cost about 3,700 LUT4, 900 ALU, 850 DFF and 2 multipliers, and no BSRAM
  or extra LUT RAM (register pairs come from the even / odd banks).
- Dropping the integer divider (`HAS_DIV=0`) made every build larger in LUT4 and slower in
  this flow, and the ALU count fell sharply: yosys builds the remaining adders differently
  without it. Cause not checked further; keeping the divider is the better choice here.
- Multipliers are not the limit (6 of 48). LUTs are: with 4 warps, 4 FP lanes would need
  about 3,500 LUT4 more than the 2-lane build, past 100%. 2 FP lanes is the most that fits
  with 4 warps; 4 FP lanes would only fit with 2 warps (estimate, not placed).
- FP-heavy code with 2 lanes runs within about 10% of 4 lanes (230 vs 208 cycles above),
  because each warp has one instruction in flight and the issue rate is shared.

Run: `python3 sim/fpu/check.py 32`, `python3 sim/fpu/check_exec.py`,
`python3 sim/fp/run_fp.py 2` (`KERNEL=poly16|poly32`, `WARPS=2|4`), and
`LIGHT=1 FP_LANES=2 sh syn/run.sh 1 4 1 1 1 1` (also `FP32=0`, `HAS_DIV=0`).

# Rasterizing triangles (feat/raster, on feat/fp), 2026-12-19

`RASTER=1` (with `WIDE=1`, `PIPELINE=1`, `ICACHE=1`, one core) adds `src/raster.sv` around the
shader core, so the GPU draws Z-tested, textured triangles.

## Split between fixed function and shaders

| step | where |
|---|---|
| triangle setup: bounding box, 3 edge functions, z / u / v planes (fixed point, vertices on a 1/16 pixel grid) | host (`sim/raster/run_raster.py`), as a 3dfx Voodoo 1 driver does |
| scan the box in 2x2 quads, coverage (edge functions >= 0, top-left rule), interpolate z / u / v | raster unit, one quad per cycle |
| start a fragment warp per covered quad, write its inputs into its registers (R1 z, R2 u, R3 v, R4 x, R5 y) | raster unit (launcher), one register per cycle |
| colour: texture fetch and any arithmetic | fragment shader on the core's warps (`TEX`, integer ops, `AND OR SHL SHR`) |
| Z test (new < old), write Z and colour | ROP, one pixel per cycle, `EMIT` hands it a quad |

New instructions (opcode 0 group, sub-op `ins[11:8]`, `sim/asm.py` knows them):
`TEX rd, rs, rt` (1) reads the texel at u = rs, v = rt (8.8 texel units, wraps, nearest, affine);
`EMIT rs, rt` (2) sends colour rs and depth rt of each lane to the ROP; with `LOGIC=1`
`AND` (3), `OR` (4), `SHL` (5), `SHR` (6). TEX and EMIT park the warp like LDR; one of each is in flight at a time.

Memories (BSRAM, shared, no register files): colour and Z buffers 128 x 96 x 16 bit (24 blocks;
x5 gives 640 x 480 for HDMI later), texture 64 x 64 RGB565 (4 blocks), instruction cache now
128 lines (still 1 block). The host loads the texture and reads the colour buffer back.

## Correctness

`python3 sim/raster/run_raster.py` (`SHADER=tex|fog`) draws a floor (2 triangles), two triangles
that cut through each other in depth, and one in front that runs off the screen edge; a Python
model of the same fixed-point arithmetic draws it too and every pixel is compared.

| shader | instructions | triangles | pixels drawn | mismatches | draw cycles |
|---|---|---|---|---|---|
| tex (texture only) | 3 | 5 | 9,727 of 12,288 | 0 | ~40,100 |
| fog (texture x per-channel depth fade) | 25 | 5 | 9,727 | 0 | ~114,700 |

3,809 quads. The plain shader is limited by EMIT / ROP (one EMIT at a time, 4 cycles per quad
in the ROP); the fog shader by instruction issue. Compute kernels still give the same results and
cycle counts on the raster build in compute mode (matmul 445 / 1054 cycles at latency 0 / 16,
FP mix kernel 0 mismatches).

## Data-memory controller

The original controller lets every one of its channels search all LSUs, one channel after another.
With 4 warps x 4 lanes and 4 channels it was about 5,400 LUT4 (raster build, 4 warps, no FP:
17,308 LUT4 with 4 channels, does not place; 11,914 with 1 channel). `controller_banked.sv`
(`DATA_MEM_BANKED=1`) gives LSU j to channel j % 4, which is its lane: same cycle counts in every
test, and 4 channels cost about as much as 1 did.

## Place & route, GW2AR-LV18QN88C8/I7 (nextpnr, after routing)

`syn/fpga_raster.sv`: gpu + shader ROM + texture as BSRAM init + a player that replays the
host's register writes. Compute data memory is a hash, as in the `LIGHT=1` runs.

| build | Fmax | LUT4 | ALU | DFF | LUT RAM | BSRAM | MULT18X18 |
|---|---|---|---|---|---|---|---|
| 4 warps + 2 FP lanes + raster + logic, banked 4 ch | 75.7 MHz | 15,095 (72%) | 3,962 | 7,028 | 261 | 32 | 6 |
| 2 warps + 2 FP lanes + raster + logic, old 4 ch | 73.3 MHz | 14,361 (69%) | 3,900 | 5,038 | 128 | 32 | 6 |
| 4 warps + raster + logic, no FP, old 1 ch | 87.1 MHz | 11,914 (57%) | 3,028 | 5,812 | 261 | 32 | 4 |
| 4 warps + raster, no FP, no logic, old 1 ch | 79.9 MHz | 11,283 (54%) | 3,016 | 5,812 | 261 | 32 | 4 |
| 4 warps + raster + logic, no FP, old 4 ch | does not place | 17,308 (83%) | 3,080 | 6,319 | 261 | 32 | 4 |

BSRAM: 29 in the gpu (colour 12, Z 12, texture 4, icache 1), 3 in the wrapper's ROMs.
The critical path of the first row is in the FP unit, as before. Logic ops cost about 630 LUT4.
Not done yet: perspective-correct texturing (HDMI: see below).

Run: `python3 sim/raster/run_raster.py`, `SHADER=fog python3 sim/raster/run_raster.py`,
`sh syn/run_raster.sh` (`WARPS`, `FP_LANES`, `LOGIC`, `DCH`, `BANKED`).

## HDMI out and a board bitstream

`src/video_dvi.sv` shows the 128 x 96 colour buffer at 640 x 480 @ 60 Hz (each pixel a 5 x 5
block) as DVI over the HDMI port: video timing, TMDS 8b/10b encoding (DC balanced), blue
channel carries the syncs. `syn/fpga_raster_hdmi.sv` is the Tang Nano 20K top:
27 MHz -> rPLL 126 MHz -> CLKDIV /5 = 25.2 MHz pixel clock; the whole GPU runs on the pixel
clock; OSER10 + TLVDS_OBUF drive the four TMDS pairs (pins from Sipeed's HDMI example).
`syn/raster_system.sv` holds the gpu, the shader ROM, the texture as BSRAM init data and the
command player; after reset (or S2) it draws the scene once. LED0 = done, LED1 = PLL locked.

Checks in simulation (no board here):

| check | result |
|---|---|
| `raster_system` as built for the board (sync shader ROM, texture init, command player) vs the testbench-driven run | 0 of 12,288 pixels differ; 52,451 cycles from start to done (2.1 ms at 25.2 MHz) |
| `video_dvi`: TMDS symbols of a frame decoded back (`sim/video/check_video.py`) vs the colour buffer at 5x | 0 of 307,200 pixels differ; hsync 96 clocks, vsync 2 lines, line disparity within 6 bits |

Place & route of the board top (nextpnr, after routing), bitstream from apycula's gowin_pack:

| build | pixel clock domain Fmax | needed | LUT4 | ALU | DFF | LUT RAM | BSRAM | MULT18X18 | PLL |
|---|---|---|---|---|---|---|---|---|---|
| 4 warps + 2 FP lanes + raster + logic + HDMI | 89.3 MHz | 25.2 MHz | 15,321 (73%) | 4,142 | 6,017 | 261 | 30 | 6 | 1 rPLL, 1 CLKDIV |

The command list sits in LUTs (`ram_style = "logic"`): in BSRAM, nextpnr reported hold
warnings on that ROM's address pins; in LUTs there are none, and it frees 2 BSRAM.

Run: `sh syn/run_hdmi.sh` (writes `syn/build/hdmi_*/tiny_gpu_raster.fs`) and
`sh sim/video/run_video.sh` (video check, after the raster sim). Not tried on a real board yet.

# Faster rasterizing (feat/perf, on feat/raster), 2026-12-19

Same scene (5 triangles, 3,809 quads, 9,727 pixels) and checks as above: every run below
matches the bit-exact model on all 12,288 pixels, and the compute kernels give the same
results and cycle counts as before. Draw cycles = from the first triangle to idle (clear not
included).

| step | change | tex shader | fog shader |
|---|---|---|---|
| before (feat/raster) | | 40,140 | 114,685 |
| A | ROP takes a whole quad per cycle: colour and Z buffers split into 4 banks by pixel parity; EMIT no longer parks the warp | 39,838 | 111,321 |
| B | texture memory dual-port, TEX unit pipelined (a new TEX every 2 cycles, 2 texels per cycle) | 25,886 | 107,469 |
| C | launcher buffers the quad (the scanner walks on), preload writes {R3, R2} in one cycle: 2 cycles for z, u, v | 24,100 | |
| D | ENTRY register: from a warp's second quad on it starts past the constant loads (fog: 25 -> 19 instructions per quad) | 24,100 | 84,781 |
| | total | 1.67x | 1.35x |

A changed little by itself (the bottleneck was the single-lane TEX unit, not the ROP), but it
makes the clear 4x faster (3,072 cycles) and removes the EMIT turn-taking for later steps.
After B-D the tex shader is limited by warp latency (each quad keeps a warp for about 20
cycles, 4 warps), the fog shader by instruction issue (0.85 instructions per cycle).

More warps (not taken, they don't fit with the FP lanes):

| warps | tex | fog | LUT4 (raster + FP, pre-route) |
|---|---|---|---|
| 4 | 24,100 | 84,781 | 16,106 (77%) |
| 6 | 17,910 | | 19,958 (96%) |
| 8 | 15,552 | 73,182 | 23,505 (113%) |

On the board the GPU now has its own clock: rPLL CLKOUTD = 126 / 2 = 63 MHz for the GPU, and
the colour buffer's read port runs on the 25.2 MHz pixel clock (`fb_clk`), so scan-out and
drawing don't share a clock. From start to done, including the clear (`raster_system`, board
build, simulated): 52,451 cycles at 25.2 MHz = 2.08 ms before, 27,201 cycles at 63 MHz = 0.43 ms now
(0 of 12,288 pixels differ from the testbench-driven run).

Board build (`syn/run_hdmi.sh`, nextpnr target 63 MHz, after routing; GPU at 63 MHz, video at
25.2 MHz). The shader ROM and the command list sit in LUTs: in BSRAM, nextpnr reported hold
warnings on those small ROMs' address pins.

| build | GPU clock domain | pixel clock domain | LUT4 | ALU | DFF | LUT RAM | BSRAM | MULT18X18 | hold |
|---|---|---|---|---|---|---|---|---|---|
| before: tex shader, everything at 25.2 MHz | 89.3 MHz (one clock) | | 15,321 (73%) | 4,142 | 6,017 | 261 | 30 | 6 | clean |
| tex shader | 83.2 MHz (needs 63) | 117.3 MHz (needs 25.2) | 15,853 (76%) | 4,178 | 6,390 | 261 | 33 | 6 | clean |
| fog shader | 74.9 MHz (needs 63) | 114.5 MHz | 15,957 (76%) | 4,184 | 6,485 | 261 | 33 | 6 | clean |

Start to done on the board (simulated `raster_system`, clear included): tex shader 2.08 ms ->
0.43 ms; fog shader 87,985 cycles = 1.40 ms. Bitstreams: `syn/build/hdmi_*_f63/tiny_gpu_raster.fs`.
Not tried on a real board yet.

# Faster rasterizing, round 2 (feat/perf2, on feat/perf), 2026-12-19

Same scene and checks (0 mismatching pixels in every run; compute kernels still correct).

| step | change | tex shader | fog shader |
|---|---|---|---|
| before (feat/perf) | tex: TEX, EMIT, RET; fog: 19 instructions a quad | 24,100 | 84,781 |
| E | RET and EMIT.R (EMIT with ins[12] set) end the warp as they issue; tex shader is TEX + EMITR | 17,138 | 77,258 (same fog code with EMITR) |
| F | `CSCALE rd, rs, rt`: each RGB565 channel of rs times rt / 32 in one instruction (red and blue share one multiply); fog body 19 -> 5 instructions | | 28,776 |
| G | TEX addresses lanes 0, 1 in EXEC and writes back straight from the memory: 2 cycles shorter | 15,407 | 27,333 |
| H | launcher takes a warp as soon as it is done; the ROP latches the quad's origin while EMIT is in EXEC | 15,266 | 26,948 |
| | total since feat/raster | 2.63x (40,140 -> 15,266) | 4.26x (114,685 -> 26,948) |

The fog picture is identical: CSCALE does the same arithmetic as the 19-instruction version
(`SHADER=fog_ops` keeps that version). Compute kernels are 3 cycles shorter because RET now
ends the warp at issue (matmul 442 / 1051 cycles at latency 0 / 16).

Board (simulated `raster_system`, GPU at 63 MHz, clear included): tex 27,201 -> 18,363 cycles
(0.43 -> 0.29 ms), fog 87,985 -> 30,018 cycles (1.40 -> 0.48 ms).

Board build after routing (nextpnr target 63 MHz):

| build | GPU clock domain | pixel clock domain | LUT4 | ALU | DFF | LUT RAM | BSRAM | MULT18X18 | hold |
|---|---|---|---|---|---|---|---|---|---|
| tex shader (feat/perf) | 83.2 MHz | 117.3 MHz | 15,853 (76%) | 4,178 | 6,390 | 261 | 33 | 6 | clean |
| tex shader (feat/perf2) | 68.7 MHz (needs 63) | 114.4 MHz | 15,970 (77%) | 4,178 | 6,350 | 261 | 33 | 10 | clean |
| fog shader (feat/perf2) | 86.6 MHz (needs 63) | 109.3 MHz | 16,003 (77%) | 4,182 | 6,409 | 261 | 33 | 10 | clean |

CSCALE uses 4 more multipliers. The GPU-side critical path of the tex build runs from the
operand registers through a multiplier to the result register (integer MUL / CSCALE); the
margin over 63 MHz is smaller than before but positive in both builds.

## Cost per triangle (feat/perf2, round 3)

`SCENE=many SIZE=s NTRI=300` draws 300 seeded triangles about `s` pixels across at random
places and depths (texture-only shader). Cycles per triangle, from the first register write to
idle:

| size | covered quads / tri | before | after |
|---|---|---|---|
| 2 px | 0.6 | 45.9 | 22.1 |
| 4 px | 1.7 | 50.2 | 22.1 |
| 8 px | 5.1 | 63.8 | 24.7 |
| 16 px | 15.9 | 108.9 | 58.3 |
| 32 px | 53.3 | 274.9 | 191.7 |

- Before, a triangle cost its 20 register writes at 2 cycles each (40 cycles, not overlapped
  with scanning) plus one cycle for every quad of its bounding box, empty or not.
- Now the host writes the next triangle into shadow registers while the scanner works (the
  scanner copies them in the cycle it finishes), the scanner leaves a row as soon as both
  right-hand pixels of a quad fail an edge that does not grow to the right, and the host (the
  testbench and the board's command player) writes one register a cycle. A small triangle
  costs about 22 cycles: its 20 writes. With 2 cycles a write (WR1=0) the 4 px case is 41.1.
- QSKIP=1 also looks one quad ahead and steps over two empty quads at once (16 px 53.4,
  32 px 172.1 cycles), but its adders did not fit on the 20K, so it is off.
- 10,000 triangles at 63 MHz: about 3.5 ms at 128x96 (small triangles, write bound; before
  8 ms). At 640x480 with ~30 px triangles roughly 35 cycles each, 5.6 ms (before ~13 ms), if
  the colour and Z buffers and the triangle stream could be fed from SDRAM.
- The 5-triangle scene: tex 15,266 -> 13,019 cycles, fog 26,948 -> 25,175.

## Perspective-correct texturing (FRCP)

- `src/frcp.sv`: FRCP (FCVT sub 3) next to each FP lane, FP16 and FP32-18. A 128-entry
  table of 10-bit r0 ~ 1/m (in LUTs, no BSRAM) and one Newton step r1 = r0 + r0 (1 - m r0),
  two multipliers per lane, 2 cycles like the other FP ops. `sim/fpu/frcp_model.py` is the
  bit-exact model: FP16 within 0.51 ulp of 1/x for every normal input (99.4% correctly
  rounded), FP32-18 within 4.6 ulp (mean 0.6 ulp) over 20,000 random inputs; a 256-entry
  table would give 1.7 ulp. `sim/fpu/check_exec.py` (fp_exec with FRCP mixed in, 16,000
  lanes) matches the model exactly.
- MULHU (opcode 0 group, sub 8): high half of the unsigned 16x16 product, for fixed-point
  multiplies on the integer lanes.
- fp_exec now registers its inputs (IREG=1): the FP-instruction decode sat in front of the
  multiplier in the same cycle and the board build missed 63 MHz (53-58 MHz). FP results
  come one cycle later (FP mix test 481 / 755 / 1437 -> 488 / 704 / 1447 cycles).
- `SCENE=floor`: a checkered floor seen at a slant (view depth 1.5 to 12), two triangles.
  `SHADER=persp`: the host sets up q = 1/w (scaled to the nearest vertex) in the z slot and
  s = 4 u q, t = 4 v q in the u, v slots, so the scanner interpolates them linearly. The
  shader: q >> 1, FCVT to FP32-18, FRCP, FMUL by 2048 * 32767, FCVT to int (w in 4.11),
  MULHU s, w and t, w, shift to 8.8, TEX, depth = 0xFFFF - q (a 1/w buffer). 12
  instructions, 4 of them FP. 0 mismatches against the model.

| floor, 969 quads | draw cycles | cycles / quad |
|---|---|---|
| affine (tex shader) | 3,505 | 3.6 |
| perspective-correct, per pixel (FRCP) | 17,755 | 18.3 |
| per quad, multiply in the shader (timing stand-in) | 9,194 | 9.5 |

- The per-pixel shader is bound by issue (12 instructions a quad, one instruction a cycle for
  the whole core) and by the FP unit (4 FP instructions x 2 passes).
- Correcting once per quad: a reciprocal unit in the scanner (about 300 LUT4 and 2
  multipliers, estimated, not built) gives w for the quad's origin. With the multiply in the
  shader it costs 7 instructions a quad (measured with a stand-in value, 9.5 cycles); with
  the multiply in the scanner too (8 more multipliers) the shader is the affine one and runs
  at about 3.6 cycles a quad. Its error grows with the slope of w across a quad.

## LUT4 by module (board build at 6d4c3e2, tex shader, 4 warps, FP 2 lanes, HAS_DIV=1)

Synthesized with the hierarchy kept (`read_slang --keep-hierarchy`, `synth_gowin -noflatten`);
the big modules (core_pipe_wide, raster) were cut by source-line ranges with `submod`. Kept
boundaries stop optimization across modules: LUT4 22,277 instead of the flat 15,970 (ALU 3,913
vs 4,178, DFF 6,406 vs 6,350, BSRAM 33 either way), so read the rows as proportions.

| part | LUT4 | ALU | DFF | other |
|---|---|---|---|---|
| FP, 2 lanes (alu32f x2, fp_exec, operand / result muxes) | 4,763 | 716 | 693 | 2 MULT |
| LSUs and data-memory controllers (compute kernels only) | 4,375 | 164 | 1,902 | |
| register files (16 pair modules 800 + read / write muxes) | 3,973 | 59 | 0 | 256 RAM16 |
| pipeline: issue, read, exec control, write back (incl. ~920 untagged) | 2,296 | 78 | 674 | |
| program-memory controller | 1,306 | 0 | 195 | |
| AND / OR / SHL / SHR / CSCALE | 1,285 | 0 | 0 | 8 MULT |
| HDMI and board side (ROM players, video, top) | 939 | 206 | 210 | |
| launcher (incl. ~880 untagged raster logic) | 883 | 9 | 83 | 5 RAM16 |
| instruction cache | 764 | 0 | 228 | 1 BSRAM |
| ROP and clear | 567 | 76 | 407 | 24 BSRAM |
| integer DIV | 513 | 1,504 | 0 | |
| TEX (core side + texture memory) | 183 | 0 | 221 | 8 BSRAM |
| scanner | 150 | 936 | 365 | |
| host registers | 107 | 37 | 596 | |
| integer add / sub / compare | 88 | 128 | 0 | |
| integer MUL | 1 | 0 | 0 | 4 MULT |

## Shared LSUs, direct memory paths, shifts on the multiplier (5f33fdc)

- 4 LSUs per core instead of 16 (one per thread per warp): the warp whose LDR / STR reaches
  EXEC takes them and waits; issue lets one memory op at a time through. On one core with one
  data channel per lane the LSUs drive the channels directly (no controller, no register
  stage). The instruction cache's refill port goes straight to program memory.
- SHL / SHR use the lane multiplier (rs * 2^n, high half of rs * 2^(16-n)), shared with MUL
  and MULHU.
- Board build (tex shader, flat synthesis): LUT4 15,153 -> 14,260 (73% -> 68%), DFF 7,150 ->
  5,933, ALU 2,684 -> 2,690, multipliers unchanged (14 MULT18X18 + 4 MULT9X9).
- Compute (4 channels, banked config): matadd 105 / 183 -> 68 / 161 cycles, matmul 442 / 1051
  -> 426 / 839 (latency 0 / 16), 0 errors. FP mix 488 / 704 / 1447 -> 492 / 609 / 1227, 0
  mismatches. Raster: tex 13,014, fog 25,160, floor persp 17,732 cycles, all 0 mismatches;
  board system sims tex 16,095, fog 28,249, floor persp 20,851 cycles, identical images.
- P&R (63 MHz target) at 5f33fdc: tex GPU 80.8 MHz, floor persp 96.1 MHz, but the fog build
  missed on six placements (50-57 MHz), always in the FP lane's first stage.

## FP lane first stage split (alu32f PIPE=2, 5e80e39)

- Stage 1a: compare, swap, exponent difference; stage 1b: alignment, conversions, multiplier.
  FP results one cycle later (FRCP delayed to match). FP mix 469 / 595 / 1235 cycles, fp_exec
  check with FRCP 0 mismatches, floor persp 17,732 -> 18,026 cycles (board 21,114), tex 13,014,
  fog 25,160, all 0 mismatches; matmul 426 / 839 unchanged.
- Board builds (63 MHz target, seed 1): tex GPU 68.7 MHz, fog 64.2 MHz (now the FP lane's
  rounding stage is the slowest), floor persp 73.8 MHz; LUT4 14,214-14,402 (68-69%), ALU ~2,700,
  DFF ~6,300, 14 MULT18X18 + 4 MULT9X9, BSRAM 33.
