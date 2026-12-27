# LUT reduction for the band HDMI build (Tang Nano 20K)

> **記録**: これは 2026-12-21 の時点の作業記録で、今の回路とは違います。今の構成は [architecture.md](architecture.md) を参照してください。


Goal: LUT4 <= 70% (<= 14515 of 20736) after packing, keeping WARPS=3, T=4 threads and,
if at all possible, FP_LANES=2.

## Done criteria

1. WARPS=3, T=4, FP_LANES=2 band board build: PnR `LUT4` <= 14515 / 20736 (70%),
   placement legal, routed, clk_gpu >= 63 MHz, bitstream packed.
2. The changes are in src/ (and syn/) on branch lut-reduce, committed.
3. src/ passes the band sims bit-exact: scene/tex, floor/persp, scene/fog_ops (and fog).
4. This file records what was changed, the measured numbers, and how to reproduce them.

Next (not part of the 70% goal): SPI slave + host bus replacing the demo ROMs.

## Starting point (branch lut-reduce, 2026-12-21)

Place & route results (nextpnr-himbaechel, `Device utilisation` LUT4 line):

| build (log in syn/build/)            | WARPS | FP_LANES | LUT4 packed       | result |
|--------------------------------------|-------|----------|-------------------|--------|
| band_bg_230936.log                   | 4     | 2        | 18290 / 20736 88% | ERROR: unable to find legal placement |
| pnr_flat2_util.log                   | 4?    | 2        | 17095 / 20736 82% | |
| pnr_flat_w3_util.log                 | 3     | 2        | 15810 / 20736 76% | |
| pnr_flat_w3_fp1_util.log             | 3     | 1        | 13784 / 20736 66% | meets 70% with one FP lane |

Synthesis only (yosys `stat`, LUT1+LUT2+LUT3+LUT4), WARPS=3, measured with `syn/exp_synth.sh`:

| variant                  | LUT1 | LUT2 | LUT3 | LUT4 | sum   | delta |
|--------------------------|------|------|------|------|-------|-------|
| base (FP_LANES=2)        | 622  | 1228 | 3262 | 5254 | 10366 |       |
| FP_LANES=1               | 569  | 1006 | 2478 | 4761 | 8814  | -1552 |
| RCP=0 (no frcp)          | 816  | 1107 | 2791 | 5199 | 9913  | -453  |
| LOGIC=0 (no AND/OR/shift)| 594  | 1189 | 3120 | 5019 | 9922  | -444  |

**Exact formula (found by agent B): packed LUT4 in nextpnr = yosys LUTSUM + ALU + 8 x RAM16SDP4.**
Check: w3 fp1 8814 + 2930 + 2040 = 13784; combo3 9260 + 2972 + 2040 = 14272. So ALU
(carry) cells cost a LUT4 slot each, and the 255 distributed-RAM cells (register files,
RAM16SDP4) cost 2040 slots, about 10% of the device. PnR is only needed for timing,
hold and legality. Placement failed at 73% and 75%, so ~70% is also the practical limit.

Older rule of thumb from FP_LANES 2 -> 1: one yosys LUT is about 1.3 packed LUT4 slots
(-1552 yosys -> -2026 packed). So 76% -> 70% needs about -1300 packed, about -1000 yosys.

RCP=0 and LOGIC=0 drop features (FRCP is used for perspective-correct texturing), so
they are not used. Constraint (user, 2026-12-21): keep a minimal general-purpose ISA —
integer add/sub/mul, AND, OR, SHL, SHR, compares/branches, all FP ops and FRCP.
Cheaper implementations are fine (e.g. one frcp shared by the two lanes); only
specialised ops (e.g. CSCALE) may become optional behind a parameter.

Direction (user, 2026-12-21, later): commands will come from an external host (the end
goal is driving a larger MMD model; skinning/physics on the host, e.g. ESP32-S3 or PC).
Demo-only logic goes: command ROM + player, texture ROM + copy at start, fixed shader ROM.
In their place a link-agnostic host bus: register writes, status polling, SDRAM word
read/write, writable program memory. Shader memory access (LDR/STR) stays. Fewer warps or
FP lanes only as a last resort. Host link: SPI, ESP32-S3 master / FPGA slave (mode 0,
SCLK oversampled in clk_gpu, no extra clock domain).

Policy (user, 2026-12-21): hardware is tight, so whatever can be done by software
(shader programs or host commands) should be, instead of fixed-function logic. Warps and
FP lanes are wanted but may go in the worst case. If possible the GPU should process
vertices too: a compute kernel (vertex transform / skinning via LDR/STR on SDRAM) started
from the host bus, followed by the triangle commands. Candidates for later: fixed-function
triangle/attribute setup in raster/band_ctl that a kernel could do instead.

DSPs are almost unused, so the main lever is moving LUT/ALU arithmetic onto them
(free at w3 fp1: MULT18X18 35/48, MULT9X9 92/96, ALU54D, MULTALU18X18,
MULTADDALU18X18 24/24 each, MULT36X36 12/12). Candidates: barrel shifters as
multiply-by-2^n, wide adders/accumulators (edge functions, interpolation), address math.

## How to measure

    SRCDIR=<copy of src> syn/exp_synth.sh <name>     # ~5-6 min, prints LUT1-4 and LUTSUM
    BAND=1 WARPS=3 FP_LANES=2 syn/run_hdmi.sh         # full synthesis + PnR + bitstream

Functional check (bit-exact against the Python model, all 76800 pixels, prints
`CHECK ... mismatches=N`, exit 0 only when N = 0). SRCDIR selects a copy of src/;
HAS_DIV / RCP / CSCALE are passed to the sim only when set. Write env vars literally (zsh):

    export PATH="$PWD/.venv/bin:$PATH" YOWASP_CACHE_DIR="$PWD/.venv/yowasp-cache"
    BAND=1 BHB=3 PP=1 TCTS=3 TCWAYS=1 WARPS=3 FP_LANES=2 LOGIC=1 SCENE=scene SHADER=tex \
      OUT=$PWD/syn/build/sim_tex python3 sim/raster/run_raster.py

Shaders and what they cover (baseline src passes all four, w3 fp2):

| SCENE / SHADER   | ops exercised                                    | time  |
|------------------|--------------------------------------------------|-------|
| scene / tex      | TEX, EMITR only (the board build's shader)       | 1:41  |
| floor / persp    | FRCP.32, FCVT, FMUL.32, MULHU, SHL, SHR, SUB     | 2:47  |
| scene / fog      | TEX, SHR, SUB, CSCALE                            | 3:29  |
| scene / fog_ops  | AND, OR, SHL, SHR, MUL and more                  | 7:59  |

CSCALE (RGB565 per-channel scale by rt/32, fog only, 4 extra multipliers) is the only
specialised op in the LOGIC group; AND/OR/SHL/SHR/MULHU are general purpose.

## Board result: WARPS=3, FP_LANES=1 (fallback that already meets 70%)

pnr_flat_w3_fp1: LUT4 13784/20736 (66%), clk_gpu 71.01 MHz after routing (PASS at 63),
bitstream syn/build/tiny_gpu_flat_w3_fp1.fs.

## Experiments

Caution: the flat yosys LUTSUM is chaotic by +-300..500 for small unrelated edits
(deterministic for a given input). Single small deltas are not reliable; compare
combinations, judge final candidates by the packed LUT4 count after PnR, and use a
hierarchical synthesis (read_slang --keep-hierarchy, synth_gowin -noflatten) to see
per-module effects.

Core side (agent C, copies in syn/build/expC/):

| tag  | change | flat LUTSUM | check |
|------|--------|-------------|-------|
| e1   | fp_exec operand buffer only holds lanes NFP..T-1; lane input 2:1 instead of 3:1 | 10192 (-174) | |
| e2   | e1 + alu32f align / f2i / i2f / normalise shifts as multiplies by 2^k on MULT18X18 (+5 per lane), one shared round+pack | 9611 (-755) | SAT-proven equal to the original alu32f (syn/build/expC/eq/run_alu.sh); persp, fog_ops, tex, check_exec 4000 2 all 0 mismatches |

e2 detail: the normalise relies on "leading-zero count >= 2 only when sum[1:0] = 0", so it
is a 17x17 multiply by the reversed leading-one position. Timing risk low-medium (stage-2
path is now leading-one -> DSP -> mux -> pack).

Core-side candidates not yet applied (numbers from a standalone core synthesis,
syn/build/expC/core_unit.sh, because flat numbers are too noisy):

| change | standalone delta | status |
|--------|------------------|--------|
| inc1: frcp 128x10 table in block ROM (TABREG, one more stage, fp_exec drops r_late so latency is unchanged) | -232 LUT, +2 SPX9 | SAT-proven equal; persp, tex, check_exec pass |
| inc1: CMP as {rs!=rt, rs==rt, 0} (the old rs-rt vs 0 was a 32-bit unsigned compare: same values) | -74 LUT, -60 ALU | needs fog_ops sim |
| CSCALE behind a parameter (specialised op) | about -194 LUT, -4 MULT18X18, -4 MULT9X9 | not implemented |
| icache valid bits in the tag BSRAM (needs a clear sweep after reset) | up to -383 LUT | not done: changes cycles after reset |
| write-back data mux (5 sources x 3 warps) | up to -741 LUT | needed while 5 sources can hit different warps in one cycle |

diff: syn/build/expC/changes_inc1.diff, tree syn/build/expC/inc1_src/.

Raster side (agent B, copies in syn/build/expB/):

| tag  | change | flat LUTSUM | check |
|------|--------|-------------|-------|
| E1   | statistics counters (n_tri_bands, n_look, n_fill) only with `TINYGPU_STATS` | 10089 (-277) | identical fb + cycles |
| E2   | E1 + band_ctl band-start correction via two 6-word shift registers, one multiply-add | 9863 (-503) | tex, persp identical fb + cycles |
| E3   | E1-E2 + command ROM (band_system) in BSRAM instead of LUTs (+2 BSRAM) | 9644 (-722) | attribute only (band_system is not in the sim); check hold warnings in PnR |

E1-E3 (keep_src) pass tex and persp with identical frames and cycle counts (tex 120967,
persp 187138). Not applied: E4+E6 (11 ALU54D adders in raster/band_ctl behind a new gpu
parameter RASTER_DSP, ALU -410) and E5 (sd_arb WD_OR): the sims rely on a hand-written
ALU54D model (syn/build/expB/sim_models/gowin_dsp_model.v) that is unchecked on hardware;
diff syn/build/expB/changes_incr_E4E5E6.diff.

## Combined: combo1 = C e1+e2 + B E1-E3 (now in src/ and syn/band_system.sv)

flat yosys LUTSUM 9387 (LUT1 816, LUT2 1273, LUT3 2793, LUT4 4505), ALU 2657,
PnR LUT4 14491 / 20736 (69.9%) — syn/build/lutexp_combo1/pnr.log.

Result (WARPS=3, FP_LANES=2, seed 1) — **meets the goal**:

| resource   | before (pnr_flat_w3) | combo1            |
|------------|----------------------|-------------------|
| LUT4       | 15810 (76%)          | 14491 (69.9%)     |
| ALU        |                      | 3064 (19%)        |
| DFF        |                      | 7523 (48%)        |
| BSRAM      | 26                   | 28                |
| MULT18X18  | 13 (w3 fp1)          | 26                |
| clk_gpu    |                      | 81.24 MHz after routing (PASS at 63; 59.33 before routing) |
| clk_pix    |                      | 97.84 MHz         |

No hold warnings (the BSRAM command ROM of E3 was a known risk). Bitstream packed:
syn/build/lutexp_combo1/tiny_gpu.fs (not yet tried on the board).

src/ after integration passes the band sims with the same cycle counts as before:
tex 120967, persp 187138, fog_ops 620698, all mismatches=0 (syn/build/int/).

Margin is small (24 LUT4 under 70%). Ready-made extra savings, in order of safety:
C inc1 (frcp table in block ROM, CMP rewrite; needs a fog_ops sim), CSCALE parameter,
B E4-E6 (ALU54D adders; needs a check of the ALU54D model on hardware).

### combo2 = combo1 + C inc1 (core_pipe_wide CMP, fp_exec, frcp table in block ROM)

Sims on syn/build/combo2/src: fog_ops 620698, persp 187138, tex 120967, fog 219034 cycles,
all mismatches=0 (unchanged cycles). PnR seed 1: LUT4 13919 (67.1%), ALU 2966, BSRAM 30,
clk_gpu 74.76 MHz — but **hold violations** (-0.12 ns) on the command ROM BSRAM
(sys.cmd, from E3). combo1 had none, so it is placement dependent; the command ROM
goes away with the SPI host bus. Seed 2: same (11 hold violations, all from the command
player's pc into the BSRAM address pins), nextpnr exits 1 for both seeds. So E3 is
reverted.

### combo3 = combo2 without E3 (command ROM back in LUTs) — current src/ and syn/

PnR seed 1: **LUT4 14272 / 20736 (68.8%)**, ALU 2972, BSRAM 28, MULT18X18 26,
clk_gpu 80.63 MHz, clk_pix 114.18 MHz, no hold violations, nextpnr exit 0, bitstream
syn/build/lutexp_combo3/tiny_gpu.fs. flat yosys LUTSUM 9260. src/ equals combo2/src
(sims above).

### rfb11 = combo3 + register read ports in BSRAM — current src/ and syn/

`src/regfile_pair_bram.sv`: each BSRAM read port is a 16 x 32 memory, row r =
{R(2r+1), R(2r)}, written with half-word enables (yosys maps it to one SDPX9B with no LUTs;
`no_rw_check` is needed, else yosys adds read-first bypass logic). The read address is
taken one cycle early from `ibuf[issue_w]` (the instruction being issued), so the data
comes out in READ as before: no pipeline change. Safe because a warp's register writes
(WB, load, FP, TEX) clear inflight on the same edge and the warp issues at the earliest one
cycle later; preload ends before the warp is even fetched.
All ports would need 24 BSRAM (3 warps x 4 lanes x 2 ports), only 18 were free, so:
`RF_BRAM_RS=1` (rs port of every warp, 12 BSRAM) and `RF_BRAM_RT=1` (rt port of warp 0,
4 BSRAM); the other rt ports stay in LUT RAM. Both default to 0 in gpu.sv / core_pipe_wide,
1 in band_system.sv and exp_synth.sh.

Sims (tex, persp, fog, fog_ops): mismatches=0, cycles unchanged.
PnR seed 1: **LUT4 13175 / 20736 (63.5%)**, ALU 2968, RAM16SDP4 127 (was 255), BSRAM 44/46,
MULT18X18 26, clk_gpu 92.23 MHz, clk_pix 109.69 MHz, no hold violations, bitstream
syn/build/lutexp_rfb11/tiny_gpu.fs (not tried on the board). flat LUTSUM 9191.
BSRAM is now nearly full (2 left): the SPI host bus frees 3 (command / texture ROMs) but
uses its own buffers and the program BSRAM, so check the count when it goes in.

### hostsw = hostd2 + vertex kernel, write-back data cache, 256-line icache (syn/host/)

- `syn/host/run_vtx.py`: MMD vertex transform like rc_xform (mmd-idf render_core.hpp):
  skin matrix (bone or pre-blended BDEF2, times view-projection, rows pre-scaled by the
  host) x position, FRCP(w), screen x / y in 12.4 and a 16-bit depth. 154-instruction
  kernel, model1052 positions, bit-exact against a Python model of every FP op
  (TEST=2 in tb_host.v: data straight into the SDRAM model, control over SPI).
  Error vs float: <= 0.062 px. Vertices in groups of 4 sharing a matrix.
- dmem_sd: two 32K-word regions (A[15]; CTRL A = 2 / 3 set base / base1): vertex chunks in
  region 0 (the host moves base per launch), matrices in region 1 (up to 1024), so models
  bigger than one window work. A read answers every channel waiting for the same address.
  Write-back with a flush when the gpu is done (status done waits for it).
- icache: ICACHE_LINES = 256 in the host build (whole program memory); valid bits moved
  into the line BSRAM, cleared by a sweep after reset (cycles of the band sims unchanged).
- CSCALE is now a parameter (gpu.sv / core_pipe_wide), 0 in the host build.

Speed (504 vertices, 252 threads): merge only 213 cycles / vertex, + write-back 163,
+ 256-line icache 160 (icache misses were not the bottleneck). Model 1052 (5036 vertices):
~0.8 M cycles, ~13 ms at 63 MHz. The data cache answers one request per ~4 cycles: the
next lever is pipelining hits; then LDR with an immediate offset (fewer instructions).
Without the trims the write-back build was 14484 (69.8%) and failed to place.

PnR seed 1: **LUT4 14081 / 20736 (67.9%)**, ALU 3090, RAM16SDP4 135, BSRAM 44/46,
clk_gpu 86.30 MHz, clk_pix 107.49 MHz, bitstream syn/build/lutexp_hostsw/tiny_gpu.fs.
Tests: band sims tex / persp / fog / fog_ops bit-exact, cycles unchanged; host raster over
SPI frame identical; kmatmul KTEST 0; run_vtx mismatches 0.

    N=500 THREADS=252 python3 syn/host/run_vtx.py

### hostd2 = hostc + compute data memory in SDRAM + data base register (syn/host/)

`syn/host/dmem_sd.sv`: the gpu's 4 data channels (16-bit words, now 16-bit addresses,
DATA_MEM_ADDR_BITS = 16) go to a 4th sd_arb client through a 64-line direct-mapped,
write-through, write-allocate cache (1 BSRAM; line = one 8-word SDRAM burst = 16 data words,
index A[9:4], tag A[15:10]). Data word A = SDRAM word dbase + A / 2 (low half for even A),
so the host writes inputs with MEMWR and reads results with MEMRD. Stores write the line
back before write_ready, so SDRAM is current when done; the cache is dropped when the
compute start rises.
CTRL A[1:0] = 2 sets dbase (bits 20:3; reset 0x1C0000): the 64K-word window moves over
all of SDRAM between launches (a big MMD model's vertices: several launches).
Host order: CTRL reset=1, PROG, MEMWR data, CTRL reset=0, **then** DCR (the GPU reset
clears it), dbase, start; poll STATUS done (bit 5); MEMRD + RDBUF.
DCR is 8 bits: at most 255 threads per launch (loop inside the kernel for more).

Tests: `TEST=1 syn/host/sim.sh OUT -` runs syn/host/kmatmul.s (4x4 matmul without DIV,
results at 0x830 and, same cache index / other tag, 0x30; dbase 0x0A0008): KTEST
mismatches=0. Raster over SPI (`syn/host/sim.sh OUT syn/build/rfb_tex`): frame identical.
PnR seed 1: **LUT4 13950 / 20736 (67%)**, ALU 3064, BSRAM 44/46, MULT18X18 26,
clk_gpu 87.98 MHz, clk_pix 109.19 MHz, nextpnr exit 0, bitstream
syn/build/lutexp_hostd2/tiny_gpu.fs (not tried on the board).

### hostc = rfb11 + SPI host bus with the compute path (syn/host/)

B's host files ported to the current src/: `syn/host/band_host_system.sv` (module
band_host_system; RASTER_DSP and sd_arb WD_OR dropped, they only exist in B's tree),
`fpga_band_host.sv`, `spi_host.sv`, `tb_host.v`, `tangnano20k_hdmi_spi.cst`,
`synth.sh`, `sim.sh`. syn/exp_pnr.sh now takes CST=.

    syn/host/sim.sh $PWD/syn/build/host_sim_tex $PWD/syn/build/rfb_tex   # REF = a run_raster.py OUT
    syn/host/synth.sh hostc && CST=$PWD/syn/host/tangnano20k_hdmi_spi.cst syn/exp_pnr.sh hostc

Sim: frame identical to the gpu-level run over SPI (117 register writes, 256 texture
bursts, PROG), RDBUF read-back mismatches=0.
PnR seed 1: **LUT4 13549 / 20736 (65%)**, ALU 3092, RAM16SDP4 127, BSRAM 43/46, MULT18X18 26,
clk_gpu 83.26 MHz, clk_pix 108.73 MHz, nextpnr exit 0, bitstream
syn/build/lutexp_hostc/tiny_gpu.fs (not tried on the board; check the SPI pins first).
The compute data memory is still B's stand-in (reads return a hash of the address,
writes fold into led_x): compute kernels can run but cannot load real data yet.

## SPI host bus (agent B, syn/build/expB/host/, not merged)

Removes the command ROM + player, the texture ROM + boot copy and btn_start.
`spi_host.sv`: SPI slave, mode 0, oversampled in clk_gpu, SCLK <= clk/8 (~7.8 MHz).
The host is a third sd_arb client with 8-word BSRAM write/read buffers; program memory is
a host-written 256x32 BSRAM; gpu reset/start/done and the device control register go
through it. Pins in tangnano20k_hdmi_spi.cst: 25 SCLK, 26 MOSI, 27 MISO, 28 CS_n
(**check against the board schematic**).

Frame: CS_n low = one frame; byte 0 command, bytes 1-3 a 24-bit argument A (big endian),
32-bit data words (big endian) from byte 4.

| cmd | name   | meaning |
|-----|--------|---------|
| 01  | REG    | A[4:0] register; each word written once reg_ready (old op 0) |
| 02  | STATUS | MISO bytes 1..: {2'b0, done, mem_busy, reg_pend, reg_ready, busy, scan_busy} (old op 1 / op 2 waits) |
| 03  | MEMWR  | A = SDRAM word address (multiple of 8), exactly 8 words, one burst write |
| 04  | MEMRD  | A = address; one 8-word burst read into the read buffer |
| 05  | RDBUF  | MISO bytes 4-35 = the 8 buffered words |
| 06  | PROG   | A[7:0] first word; following words to consecutive addresses |
| 07  | CTRL   | A[0]=0: bit0 gpu reset (hold), bit1 compute start (level); A[0]=1: word[7:0] -> device control |

Test: host/run_host_sim.sh (tb_host.v replays the scene over SPI at clk/8: 117 register
writes, 256 texture bursts, the shader via PROG): SDRAM frame bit-exact, MEMRD/RDBUF
read-back matches.

Cost (flat, on B's tree without the core changes), P = LUTSUM + ALU:
old player 12022, host bus with compute tied off 12099 (same within noise, 3 BSRAM
fewer), host bus + compute path 12712 (+610: the dispatcher / compute path, pruned today
because start = 0). PnR of host + compute on B's tree: 15164 (73%) placement failed;
without the ALU54D adders 15590 (75%) also failed.

Estimate on combo3 (14272): host bus without compute ~14350 (69%); with compute ~14960
(72%), over the limit. On rfb11 (13175): ~13250 (64%) and ~13860 (67%): fits.

## Next candidates (to make room for the compute path / vertex processing)

1. Done (rfb11, -1097 LUT4). The remaining rt ports of warps 1-2 (8 BSRAM, -512 slots)
   need BSRAM freed elsewhere.
2. B E4-E6: 11 ALU54D adders for raster attributes and band_ctl (-426 packed, measured in
   PnR); needs the ALU54D behaviour checked on the board.
3. CSCALE behind a parameter: about -194 LUT, -8 DSP (fog shader only).
4. icache valid bits into the tag BSRAM: up to -383 LUT (changes cycles after reset).

Reproduce:

    SRCDIR=$PWD/src syn/exp_synth.sh now && syn/exp_pnr.sh now      # or BAND=1 WARPS=3 syn/run_hdmi.sh
