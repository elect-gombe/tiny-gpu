# Texture cache, band rendering and SDRAM on the Tang Nano 20K

Branch `feat/sdram` (on `feat/perf2`), 2026-12-20. All numbers are from
simulation (`sim/raster/run_raster.py`, `sim/sdram/*`) against the SDRAM model in
`sim/sdram/sdram_model.v`, which checks the SDRAM timing; every run listed has 0
pixel mismatches against the Python model and 0 SDRAM timing errors.

## Why the texture took 8 BSRAM blocks

The old 64x64x16-bit texture is 4 blocks' worth of data but used 8. yosys maps a
Gowin true dual-port memory and, to emulate read-first behaviour when both ports
touch the same address, it builds a second copy. Marking the memory
`(* no_rw_check *)` (we never read and write the same texel in one cycle) brings it
back to 4 blocks.

## GW2AR-18 built-in SDRAM

- 2M x 32 bits (8 MB): 2048 rows, 256 columns, 4 banks. Word address used here:
  `{row[10:0], bank[1:0], col[7:0]}`.
- The open toolchain reaches it: apycula's chip database has the GW2AR-18C pin list
  (`O_sdram_clk`, `O_sdram_cke`, `O_sdram_cs_n`, `O_sdram_cas_n`, `O_sdram_ras_n`,
  `O_sdram_wen_n`, `O_sdram_dqm[3:0]`, `O_sdram_addr[10:0]`, `O_sdram_ba[1:0]`,
  `IO_sdram_dq[31:0]`). The top-level port names must match exactly.
- `src/sdram_ctrl.sv`: BL8 bursts, several bursts per open row, auto-precharge on
  the last burst, refresh, CL 2 or 3. Random test (`sim/sdram/tb_sdram.v`):
  2,000 requests, 84,136 words, 0 errors.

## Texture cache (`src/tex_cache.sv`)

Texture up to 256x256 lives in SDRAM in square tiles; the 4,096-texel cache in
BSRAM is indexed in 2D so neighbouring texels share a line. Up to 3 requests are
in flight, lanes that hit are answered while the others wait for the fill.

128x96 framebuffer, draw cycles for frame 1 (cold) / frame 2 (warm),
GPU and SDRAM at the same clock, 1 word per cycle:

| scene | BSRAM texture | 4x4 tiles | 8x8 tiles | 4x4, 2-way | 8x8, 2-way |
|---|---|---|---|---|---|
| 64x64 textured scene | 13,014 | 15,987 / 13,013 | 15,137 / 13,013 | 16,686 / 13,969 | 15,834 / 13,969 |
| 64x64 floor, perspective | 18,026 | 18,702 / 17,969 | 18,589 / 17,969 | | |
| 256x256 floor, perspective | (does not fit) | 36,804 / 36,383 | 43,353 / 43,256 | 36,175 | 42,723 |

- SDRAM efficiency of a fill (words moved / SDRAM busy cycles): 4x4 tiles 0.50,
  8x8 tiles 0.80. Short fills spend most of the time on activate/precharge.
- The 256x256 floor is minified far away, so an 8x8 tile brings in texels that are
  never used (overfetch) and 4x4 wins there; for a texture that is close to 1:1,
  8x8 wins. Mipmaps would remove the overfetch case.
- 2 ways cut misses by only 3-5% and cost a cycle of lookup, so they were slower.

## Band rendering (`src/band_ctl.sv`, `src/raster.sv`)

320x240 frame in SDRAM; only colour + Z for one band (8 or 16 lines) sit in BSRAM,
two bands when ping-ponged (PP). Triangles are binned once, into the band where
they start; a triangle that continues into the next band is carried with its edge
values saved, so later bands do not re-scan the whole list. Bins keep submission
order. A finished band is written to SDRAM while the next one renders; the
scan-out (`src/fb_scan.sv`) reads two lines ahead from SDRAM.

Render cycles after binning:

| scene | 8 lines, PP | 16 lines, PP | 8 lines, no PP | 16 lines, no PP |
|---|---|---|---|---|
| textured scene (5 triangles x2.5) | 104,097 | 99,906 | 145,934 | 145,401 |
| 400 triangles | 89,223 | 77,442 | 107,178 | 93,825 |

- Binning 400 triangles: about 23,300 cycles (58 per triangle).
- 16-line bands load each triangle fewer times (400 triangles: 598 loads instead of
  801, 198 carries instead of 401).
- Without ping-pong the GPU waits for the write-out of every band; with it the
  write-out is hidden.
- Band write-out moves 38,400 words in 40,080 cycles (efficiency 0.96); fetching
  triangle records about 0.74.

## SDRAM at 120 MHz, GPU at 60 MHz

One rPLL: 27 MHz / 9 x 40 = 120 MHz (IDIV_SEL 8, FBDIV_SEL 39, ODIV_SEL 8, VCO
960 MHz, PFD 3 MHz), CLKOUTD /2 = 60 MHz for the GPU. Both come from the same
PLL, so the 2:1 crossing is synchronous (`src/sdram_2x.sv`). HDMI keeps its own PLL
(126 MHz, /5 = 25.2 MHz). Settings checked with apycula `gowin_pll`.

Results:

- 120 MHz with the same 32-bit path to the GPU barely helps (64x64 scene 15,133
  vs 15,137; 256x256 floor 43,192 vs 43,353), because the GPU side still takes one
  word per 60 MHz cycle.
- Letting the cache take two words per GPU cycle (`FW=2`, cache entries are 32 bits
  = 2 texels) is what helps. 64x64 scene cold 15,137 → 14,338 (a miss went from
  about 40 to 25 cycles). 256x256 floor:

| tiles | 1x, 1 word | 2x, 1 word | 2x, 2 words |
|---|---|---|---|
| 4x4 | 36,804 / 36,383 | 36,661 / 36,285 | 31,908 / 31,517 |
| 8x8 | 43,353 / 43,256 | 43,192 / 43,091 | 31,684 / 31,816 |

The fill of a 256x256 floor is about 25% faster per frame and 4x4 vs 8x8 no longer
matters much, since the shorter fills hide the overfetch.

## Board build

`syn/fpga_band_hdmi.sv` + `syn/band_system.sv` (4 warps, 2 FP lanes, raster with texture cache
and band rendering, HDMI scan-out from SDRAM). The command list now sits in the boot ROM (BSRAM)
with the texture, and `sim/raster/tb_band_sys.v` (`SYS=1` in `run_raster.py`) runs this whole
board system against the SDRAM model: 320x240 scene, 0 mismatches.

It does not place on the 20K yet. nextpnr's LUT4 count includes LUT RAM: one `RAM16SDP4`
takes about 9 LUT4 positions (the count is reproduced from yosys within 40 as
LUT + ALU + 9 x RAM16SDP4). With 436 LUT RAM cells (256 of them the register files) the full
build is at 88% LUT4 and placement fails; it also failed at 80% with one FP lane. 2 warps with 1
FP lane (66%, 308 LUT RAM cells) placed and routed: GPU clock 68 MHz, SDRAM clock 174 MHz,
pixel clock 108 MHz, with hold-time errors left on the 60 MHz clock (boot ROM address).

### What each feature costs

Each line removes one feature from the full build (flat synthesis, `syn/feature_cost.sh`) and
gives the LUT4 drop, as nextpnr counts LUT4 (LUT RAM included). Full build: 18,616 LUT4
(estimate; nextpnr packing reported 18,347), 436 LUT RAM, 44 BSRAM, 16 MULT18. Device: 20,736.
Lines overlap where noted, so they do not add up.

| removed | LUT4 | share of build | share of device | other |
|---|---|---|---|---|
| raster unit in total (scanner, launcher, ROP, band buffers, texture cache, band control) | -6,342 | 34.1% | 30.6% | LUT RAM -156, BSRAM -37 |
| FP, both lanes (includes FRCP) | -4,855 | 26.1% | 23.4% | MULT18 -6 |
| warps 4 -> 2 | -2,999 | 16.1% | 14.5% | LUT RAM -128 |
| register files (256 LUT RAM, from the count) | ~2,300 | ~12% | ~11% | |
| FP 2 -> 1 lane | -1,996 | 10.7% | 9.6% | MULT18 -3 |
| band control (part of raster) | -1,592 | 8.6% | 7.7% | LUT RAM -36, BSRAM -1 |
| texture cache (part of raster) | -1,282 | 6.9% | 6.2% | LUT RAM -34, BSRAM -4 |
| SDRAM 120 MHz path -> one clock (FIFOs, two-word fills) | -876 | 4.7% | 4.2% | LUT RAM -24 |
| FRCP (part of FP) | -844 | 4.5% | 4.1% | MULT18 -4 |
| SDRAM controller and its FIFOs | -701 | 3.8% | 3.4% | LUT RAM -24 |
| AND / OR / SHL / SHR / CSCALE / MULHU | -652 | 3.5% | 3.1% | MULT18 -6 |
| boot ROM texture | -496 | 2.7% | 2.4% | BSRAM -4 |
| HDMI and scan-out | -421 | 2.3% | 2.0% | BSRAM -1 |
| MULHU only (part of the line above) | -352 | 1.9% | 1.7% | |
| icache 128 -> 32 lines | -344 | 1.8% | 1.7% | goes to LUT RAM (+18), BSRAM -1 |
| data channels 4 -> 1 | -213 | 1.1% | 1.0% | |
| bands 16 -> 8 lines | -185 | 1.0% | 0.9% | BSRAM -16 |
| band ping-pong off | -165 | 0.9% | 0.8% | BSRAM -16 |
| CSCALE only (fog) | -78 | 0.4% | 0.4% | MULT18 -6 |

## Shading in general instructions

To see what moving the fixed-function parts into the shader would cost, the `g_*` shaders in
`sim/raster/run_raster.py` compute z, u, v (and more) from the quad's x, y and plane equations
in FP32-18 (`A = a0 + dx x + dy y`: 2 FMUL + 2 FADD, then FCVT), with no help from the scanner
and no FRCP. Coefficients are made-up constants, so only the cycle counts mean something
(128x96 scene, 3,809 quads, 4 warps, 2 FP lanes). fps: one full 320x240 coverage (19,200 quads)
at 60 MHz.

| shader | FP instr | cycles / 2x2 | fps |
|---|---|---|---|
| texture with scanner z/u/v (today) | 0 | 3.4 | (not shader-bound) |
| texture, planes in the shader | 17 | 38.8 | ~80 |
| perspective, Newton reciprocal (FRCP version 18.3) | 25 | 57.4 | ~54 |
| per-pixel Lambert (normal planes, normalize, N.L) | 50 | 109.4 | ~29 |
| shadow-map test | 32 | 76.0 | ~41 |
| outline (edge distance planes) | 32 | 81.8 | ~38 |
| texture, coefficients loaded per quad (LDR + ADD) | 17 | 105.8 | ~30 |

Time is about 2.2 cycles per FP instruction (4 threads on 2 FP lanes); the rest hides behind it.
Loading per-triangle coefficients with LDR costs about 67 cycles for 9 of them, so the shader
needs them in registers (a constant / uniform register file). Removing the scanner's z/u/v
stepping saves about 690 LUT4 and FRCP about 840. A multiply-add would take a plane from 4 FP
instructions to 2.

### Constant memory, LDC and FMA (`ATTR = 0`, `FMA = 1`)

With `ATTR = 0` the raster unit no longer steps z/u/v. The host writes each triangle's plane
coefficients (FP32-18 words, register 12 = CDATA) into an 8-slot constant memory (128 x 32 in
BSRAM); the launcher preloads R1 = the slot's base, R2 = x, R3 = y. The shader reads a word
with `LDC.32 rd, R1, #k` (a register pair).

`FMA.32 rd, rs, rt, #k` computes `rs * C[k] + rt`, where C[k] is word k of the warp's triangle
constants (the core keeps each warp's slot base from the R1 preload, and reads the word in the
READ stage like LDC). A plane is then `LDC a0; FMA x, dx; FMA y, dy` (3 instructions, was 7).
Each FP lane gets a multiplier in front (`fp_exec` `FMA = 1`); products enter the lane 2 cycles
later as an FADD with the addend, so an FMA takes one lane slot, not two. FMUL becomes FMA
with addend -0 (exact), and the lane's own multiplier goes away. The product is rounded before
the add (two roundings), and the Python model does the same. A non-multiply FP instruction
waits 3 cycles after a multiply so the two don't meet at the lane.

Real hardware in simulation (128x96 scene, 3,809 quads, 0 mismatches against the model):

| shader | cycles / 2x2 | fps (320x240, 60 MHz) |
|---|---|---|
| texture, scanner z/u/v (`ATTR = 1`) | 3.4 | |
| texture, planes with LDC + FMUL/FADD | 48.7 | ~64 |
| texture, planes with FMA | 34.6 | ~90 |
| texture + fog, LDC + FMUL/FADD | 52.1 | ~60 |
| texture + fog, FMA | 37.8 | ~83 |

The old FMUL/FADD shader on FMA hardware takes 52.1 (+7%: FMUL's 2 extra cycles of latency).

LUT4 (band board build, flat synthesis, nextpnr count incl. LUT RAM):

| build | LUT4 | DFF | MULT18 |
|---|---|---|---|
| base (`ATTR = 1`, FRCP) | 18,616 | 6,426 | 16 |
| `ATTR = 0` | 17,030 | 5,693 | 16 |
| `ATTR = 0`, `FMA = 1` | 17,579 | 5,947 | 16 |
| `ATTR = 0`, `FMA = 1`, no FRCP | 16,911 | 5,732 | 12 |

FMA costs about 550 LUT4 for 2 lanes and no extra multipliers.

## Fitting the band build on the 20K (status)

Board build with `ATTR = 0`, `FMA = 1`, no FRCP, 4 warps, 2 FP lanes, icache 128 lines:
nextpnr counts 16,611 LUT4 (80%), DFF 51%, LUT RAM 380 / 648, BSRAM 43 / 46. The full
board-system simulation (boot ROM, SDRAM, bins, bands, 320x240, shader with LDC + FMA) gives 0
mismatches, and so does the band simulation of the gpu alone.

Placement fails: HeAP stops with "Unable to find legal placement" after about 1.5 hours; with
`--placer-heap-beta 0.98 --placer-heap-no-ctrl-set` it was still legalising after an hour;
the SA placer did not finish its initial placement; this nextpnr has no static placer for
Gowin. Band builds have placed up to about 66% and failed from about 73-75%, so about 1,400
LUT4 more have to go. 4 warps, 2 FP lanes and 128 icache lines stay.

Tried and dropped:

- A small scanner (one adder per edge, 4 cycles a quad, `SSCAN`): LUT4 16,911 -> 17,023
  (+112). The adders it removes are carry-chain ALU cells (-330), but the input muxes that let
  one adder do 4 jobs are LUTs (+442). Texture 34.6 -> 35.8 cycles / 2x2, fog 37.8 -> 38.1.
- icache 128 -> 64 lines saves 337 LUT4, but the icache stays at 128.

Where the logic is (coarse count of mux / adder / compare bits before mapping, same build):
core 5,153 (of it the register write-port select ~1,640), FP lanes 5,037, band control
2,486, raster unit 1,641 (scanner edge adders ~250), texture cache 1,033, register-file
glue 804, board system 753, video 714, SDRAM controller 679.

The two big items:

1. Register write-port select: each of the 16 register files (4 warps x 4 lanes) picks its
   write from ALU, FP, TEX, load and launcher preload. Merging sources (one shared write bus
   for TEX and loads, preload on the FP bus) with a 1-cycle wait on a clash would remove
   whole mux inputs (roughly 250 LUT4 per input).
2. Band control (`band_ctl.sv`): binning, the active list (carry) and merging the two lists.

Plan for band control (branch `wip/core-binning`, written but not yet simulated): binning
moves to a kernel on the core. The bin phase writes each record to SDRAM and {y1, y0} to a y
table (BSRAM); at render the raster unit launches the kernel on all warps (R1 triangles, R2
thread, R3 bands); thread t writes the id lists of bands t, t + 16, ... (one id a word at
BBASE + band * 1024, 0xFFFF at the end) through a store port for core addresses 0x8000..
(a store to band 31 is dropped, so a miss needs no branch). Then each band loads the
triangles of its list; a triangle that crosses bands is loaded again and the scanner skips
the rows above the band, so the carry queue, the active list and the list merge go away.
Expected about -1,000 to -1,300 LUT4; the y table limits a frame to 1,024 triangles. Still to
do: the testbench's debug monitor names `band_ctl` signals, then simulation, LUT count and the
kernel's cycles a frame.

## Next ideas

- Mipmaps (removes overfetch on minified textures).
- Answering hits while a fill is in progress, deeper miss queue.
- Spreading consecutive tiles across banks to overlap activates.
- Fewer LUTs so the band build has margin on the 20K.
