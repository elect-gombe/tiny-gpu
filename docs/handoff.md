# Handoff: tiny-gpu on the Tang Nano 20K (state on 2026-12-20)

Notes for whoever picks this up next. The findings themselves are in `docs/sdram_band.md`;
this file says where things are, what was tried, what is half done and how to run it.

## Branches (fork elect-gombe/tiny-gpu; nothing goes upstream)

| branch | what it holds |
|---|---|
| `master` .. `feat/perf2` | PRs #1-#8 in the fork, stacked (warps, pipeline, icache, 16-bit x 32 registers, FP16 / FP32-18, raster unit, performance x2). PR #8 is open. |
| `feat/sdram` | on top of `feat/perf2`, no PR: texture in SDRAM behind a cache, 320x240 band rendering, SDRAM at 120 MHz / GPU at 60 MHz, board-system test, feature costs, shading in general instructions (`ATTR = 0`, constant memory, LDC), FMA. Last commits: `988934d` FMA, `aa47ed9` docs status. |
| `wip/core-binning` | `aa84f33` on top of `988934d`: binning moved to a kernel on the core (`SWBIN`). Written, not simulated. See below. |

## Standing constraints from the user

- 4 warps and 2 FP lanes stay ("FP1レーンやワープ減らしはありえん"). The icache stays at 128 lines.
- BSRAM is for shared memory (caches, shared texture), not register files.
- Work that programmable shading would dilute anyway goes to the general core, even at a
  lower pixel rate: shading, lighting, shadow tests, outlines; fixed-function only where a
  general speed-up does not do it.
- Push to the fork at milestones and write findings to Markdown; ask before opening any PR.
- Don't re-run placement of the same build with other placer settings; place again only once
  LUT is clearly lower.
- Reports to the user in Japanese.
- Big changes (like the core binning) go to their own session.

## Where the board build stands

Configuration: `fpga_band_hdmi` (band rendering, HDMI 640x480 from a 320x240 frame in SDRAM),
4 warps, 2 FP lanes, `ATTR = 0` (shader evaluates z, u, v from plane equations), `FMA = 1`,
`RCP = 0` (no FRCP), icache 128, `TEX_GEN = 1` (texture made at boot), `BHB = 4` (16-line
bands), `PP = 1`, `TCTS = 3` (8x8 tiles), SDRAM 2x.

- nextpnr: LUT4 16,611 / 20,736 (80%), DFF 8,077 (51%), RAM16SDP4 380 / 648, BSRAM 43 / 46,
  MULT18X18 10. Flat yosys estimate (LUT + ALU + 9 per LUT RAM): 16,911.
- Placement fails ("Unable to find legal placement", HeAP, ~35 min). Band builds placed at
  66% (2 warps, 1 FP lane: clk_g 68.2 MHz, hold violations on clk_g at the boot ROM address)
  and failed from ~73-75%; a non-band build placed at 77%. So about 1,400 LUT4 have to go.
- Simulation: board-system test (boot ROM, SDRAM, bins, bands, 320x240, gtex shader with LDC +
  FMA) 0 mismatches, 821,783 cycles; gpu-level band test with the general shader 0 mismatches.

Speed (128x96 scene, 3,809 quads, draw cycles = MARK1 - MARK0 in the log):

| shader | cycles / 2x2 |
|---|---|
| texture, scanner z/u/v (`ATTR = 1`) | 3.4 |
| texture, LDC + FMUL/FADD planes | 48.7 |
| texture, LDC + FMA planes | 34.6 (~90 fps 320x240 at 60 MHz) |
| texture + fog, FMA | 37.8 |

LUT4 of the steps (same flat estimate): base `ATTR = 1` with FRCP 18,616; `ATTR = 0` 17,030;
+ FMA 17,579; + no FRCP 16,911. Per-feature table (base 18,616): raster 34.1%, FP 2 lanes 26.1%,
warps 4 -> 2 16.1%, register files ~12%, FP 2 -> 1 10.7%, band control 8.6%, texture cache
6.9%, SDRAM 2x extras 4.7%, FRCP 4.5%, SDRAM controller 3.8%, logic ops 3.5%, boot ROM
texture 2.7%, HDMI 2.3%, icache 128 -> 32 1.8%.

Coarse count of mux / adder bits before mapping (FMA, no FRCP build): core 5,153 (register
write-port select ~1,640 of it), FP lanes 5,037, band control 2,486, raster unit 1,641
(scanner edge adders ~250), texture cache 1,033, register-file glue 804, board system 753,
video 714, SDRAM controller 679.

## What was tried today and what became of it

| change | result | kept? |
|---|---|---|
| `ATTR = 0`: constant memory (8 slots x 16 words, BSRAM), `LDC`, launcher preloads R1 slot base, R2 x, R3 y | -642 LUT4 with FRCP still in; 0 mismatches | yes (`5b548ce`) |
| FMA `rs * C[k] + rt` with a triangle constant: a multiplier in front of each FP lane, products enter as FADD 2 cycles later; FMUL = FMA + (-0) | +549 LUT4, plane 7 -> 3 instructions, texture 48.7 -> 34.6 | yes (`988934d`) |
| no FRCP (`RCP = 0`) | -668 LUT4 | in the board configuration (perspective needs a Newton shader then) |
| icache 128 -> 64 lines | -337 LUT4 | no (user keeps 128) |
| small scanner (`SSCAN`, one adder per edge, 4 cycles a quad) | +112 LUT4 (ALU -330, mux LUT +442), ~3% slower | no, reverted, not committed |
| placement of the 80% build: HeAP, HeAP beta 0.98 + no ctrl-set, SA | all failed or hung | stop repeating |
| FP 1 lane / fewer warps | cancelled by the user | no |
| packed FP16 (two FP16 ops per FP32-18 lane) | estimate only: ~2,000-2,600 LUT4, helps only lighting / outline (~120 -> 95 cycles all-in); 4 FP lanes would be ~+4,000 | not done |

## wip/core-binning: binning in a kernel on the core

Idea: keep in hardware only what moves data (record writes, list fetch, triangle load into the
shadow registers, band write-out and clear); the core decides which triangles go in which band.
No carry hand-off and no list merge: a triangle that crosses bands is loaded again for each
band and the scanner skips the rows above the band. The user OK'd dropping the carry.

Files (all behind `SWBIN = 1`, which needs `BAND`, `ATTR = 0`, pair register files):

- `src/band_ctl_sw.sv` (new): bin phase writes the 32-word record to SDRAM (as before) and
  `{y1, y0}` (8 bits each) to a y table; render: pulses `k_go`, waits for `k_started`, then
  for `pipe_idle` and an empty list-write queue; then per band fetches the list in 8-word
  chunks from `BBASE + band * 1024` (one id a word, 0xFFFF ends it), loads each record (4
  bursts) into the shadow registers through `hw_*`, `tri_go`; write-out and clear as before.
  SDRAM clients: 0 list writes (8-entry queue, one word a request, stores to band 31
  dropped), 1 fetch, 2 write-out, 3 records.
- `src/raster.sv` `SWBIN`: y table (`ytab`, BSRAM, 2^YTB = 1,024 entries, so 1,024 triangles a
  frame); load / store port `sp_*` (loads read the y table, one lane a cycle, data a cycle
  later; stores go to band_ctl_sw's queue); `KENTRY` in host register 13; kernel launch in
  the launcher (`kmode`, `k_left`: preloads R1 = triangles, R2 = thread 0..15, R3 = bands,
  starts at KENTRY; `warm` cleared afterwards so the shader's set-up code runs again);
  scanner `skip_row` steps one row a cycle until `qy` reaches `band_y0`; `s_carry` off.
- `src/gpu.sv` `SWBIN`: core 0's data addresses are 16 bits (`CAB`); addresses with bit 15 set
  go to the raster unit's `sp_*` port, the rest to the data memory ports as before.
- `sim/raster/run_raster.py` `SWBIN=1`: `bin_kernel(bh)` is appended to the shader, `0d
  <kern>` sets KENTRY; `-G SWBIN` passed to all netlists.
- `syn/band_system.sv`, `syn/fpga_band_hdmi.sv`: `SWBIN` parameter passed through.

The kernel (thread t does bands t, t + 16, ...; branches follow lane 0, which has the
lowest band; CMP sets n when the registers differ and z when equal, the original kernels'
flags, so loops test equality): for each id it loads the y table entry, works out
`miss = ((y1b - y0) | (y1 - y0b)) >> 15` without a branch, stores the id at
`ptr | (miss * 0x7C00)` (band 31 when it misses, dropped) and adds `1 - miss` to `ptr`;
0xFFFF at the end of each list.

Where it stops: yosys elaborates the gpu netlist; iverilog stops because
`sim/raster/tb_raster.v` (lines ~96-97, a debug monitor `bdbg`, and lines ~153-154, the `BAND loads / carries` line) names `band_ctl` signals
under `bandc.ctl.*` that the SWBIN build doesn't have.

Next steps, in order:

1. Guard or retarget the debug monitor in `tb_raster.v` (and `tb_band_sys.v` if it has one)
   for `bandsw.ctl`.
2. `GEN=1 FMA=1 SWBIN=1 SHADER=gtex BAND=1 TEXC=1 SD2X=1 TCTS=3 BHB=4 PP=1 SCENE=scene` until
   0 mismatches; then `BHB=3` (8-line bands, 30 bands: threads 0..13 do two).
3. Check the kernel's cycles (render start to first `tri_go`) and the frame total against the
   old band control (`gn_band` run: 0 mismatches with the old flow).
4. LUT: `syn/feature_cost.sh` or a flat stat with `-G SWBIN=1`; expected -1,000 to -1,300.
5. Board-system sim (`SYS=1 ... SWBIN=1`), then `syn/band_pnr.sh` once LUT is well under 75%.

Things to watch: the core's LDR / STR on the board build had no data memory before (the
data ports are a stub in `band_system.sv`), so this is the first real use of the shared
LSUs there; `pipe_idle` must cover the kernel's warps; the cmem slot / `ck` logic relies on
`tri_go` closing each slot, as with the old band control.

## Other LUT ideas (estimates)

- Register write-port select: 16 register files each pick from ALU, FP, TEX, load and
  preload. Sharing a bus (TEX + loads, preload on the FP bus) with a 1-cycle wait on a clash
  removes ~250 LUT4 per merged source.
- Band control to the core (above): -1,000 to -1,300.
- TEX address calculation into the shader: ~-425.
- CSCALE (fog) via FMA: ~-70.
- Early Z (offered, not decided): saves shading, not LUT.

## How to build, simulate and place

- Simulation of the gpu (iverilog on a yosys netlist):
  `GEN=1 FMA=1 SHADER=gtex SCENE=scene OUT=sim/build/x python3 sim/raster/run_raster.py`
  (128x96, ~5 min). Add `BAND=1 TEXC=1 SD2X=1 TCTS=3 BHB=4 PP=1` for 320x240 bands (~1.5 h).
  The log ends with `CHECK ... mismatches=N`; draw cycles are MARK tag 1 minus tag 0.
  Other switches: `FMAHW` (FMA hardware with an old shader), `TEXGEN=1`, `REPEAT`.
- Board-system simulation (band_system.sv + SDRAM model, `tb_band_sys.v`): add `SYS=1
  TEXGEN=1` (~20 min). `NOSIM=1` only writes `prog.hex` / `boot.hex` for synthesis.
- LUT of one variant (flat yosys, no placement, ~3 min):
  `HEXDIR=sim/build/sysf syn/feature_cost.sh <tag> "ATTR=0 FMA=1 RCP=0 TEX_GEN=1 TEX_WORDS=0 BOOT_WORDS=256"`
  (prints the LUT4 estimate nextpnr would report; 3rd / 4th arguments remove cell types or
  set `-D MEAS_*` defines for ablations).
- Place & route: `syn/band_pnr.sh <tag> "<-G overrides>" "<nextpnr args>"` (seed via `SEED`,
  target 60 MHz). Older flows: `syn/run_hdmi.sh` (non-band and band boards, makes `.fs` with
  apycula's `gowin_pack`).
- FP unit reference model: `sim/fpu/check.py` (`check.ref(op, fmt, sub, rs, rt, rne, denorm)`).
