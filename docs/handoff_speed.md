# Hand-off: speed branch (state 2026-12-21, evening JST)

> **記録**: これは 2026-12-21 の時点の作業記録で、今の回路とは違います。今の構成は [architecture.md](architecture.md) を参照してください。


Start here if you continue this work in a new session. Details and history are in
docs/speed.md (sections 1-9 and "Next").

## Branches and PRs (fork elect-gombe/tiny-gpu, nothing upstream)

- `lut-reduce` — the user's PR #9 (the synthesizable 20K build this work started from).
- `speed` — this work, PR #10 (speed -> lut-reduce). Every change below is a parameter; the
  defaults still build the PR #9 design (SB=0, FP16=1, FPRF=0, FP_IREG=1, FP_FPIPE=2).
- The board build is **3 warps** (WARPS_PER_CORE=3 in syn/host/synth.sh / sim.sh), like PR #9.

## The recommended configuration so far

`FPRF=1 SB=2 FP16=0 FP_IREG=0` (FP_FPIPE=2), with the F-register programs:
gtexf / gtexcf shaders (sim/raster/run_raster.py), run_vtx.py `kernel_f`, run_setup.py `kernel_f`.
The scripts pick the F kernels when FPRF=1 and add the SB=2 wait fields when SB=2.

| Build (3 warps) | nextpnr packed LUT4 | GPU clock |
|---|---|---|
| PR #9 / speed defaults (k16) | 14,012 | 84.9 MHz |
| FP_IREG=0 (FP 7 cycles) | 14,006 | 66.8 MHz (placed) |
| + FP16=0 | 13,666 | - |
| + FP16=0 + SB=2 | 14,157 | - |
| + FP16=0 + FPRF=1 | 12,835 | - |
| + FP16=0 + FPRF=1 + SB=2 | 13,519 | 56.1 MHz (placed; FAILS 63, passes ~55) |

Whole-system simulations of FPRF=1 SB=2 FP16=0 FP_IREG=0 (all 0 mismatches against the models):

| Run | Before | Now |
|---|---|---|
| vertex N=500 (run_vtx.py, SPI system) | 78,432 cycles | 61,584 (-21.5%) |
| setup 400 triangles (run_setup.py) | 182,352 | 166,512 (-8.7%) |
| render many400 (run_raster.py, gtex -> gtexf) | 479,304 | 313,381 (-34.6%) |

## Design in one page

- **FPRF=1** (src/core_pipe_wide.sv, src/rf_shared.sv): R0..R31 16-bit and F0..F31 32-bit
  (FP32-18), each a file shared by the warps, rows {warp, reg}, two BSRAM copies per lane for the
  two read ports; 16 blocks as before. One write port per file: WB and FP-unit results reserve
  their cycle at issue (`rsv_i`, `rsv_f`); TEX answers wait in tex_cache (`r_ready`), loads in the
  LSUs, the raster preload in the launcher (`preload_ok`). Needs FP16=0 and SHLSU (default).
- **ISA additions** (sim/asm.py): F registers; every FP op is FP32-18 on F; FCVT kind 0 int16->F,
  1 F->int16, 2 F's high half -> int16 (exact, used for sign / zero tests), 3 FRCP; LDC.F, CONST.F
  (imm << 16), LDR.F / STR.F (two words k, k+1). Encoding table: docs/speed.md section 7.
- **SB=2** (barrier style scoreboard): per warp an FP-in-flight count, pending load / TEX, integer
  results checked against READ / EXEC / WB. Each instruction carries a 4-bit wait field in unused
  bits, filled by sim/sbann.py after assembly (field 0 = wait for everything). SB=1 (a busy bit per
  register) works but costs ~1,600 LUT more.
- **FP16=0**: no FP16 format (alu32f / fp_exec ONLY32).
- **FP_IREG=0**: FP 8 -> 7 cycles; the FRCP table stays in BSRAM (src/frcp_tab.sv, read early).
  FP_IREG=0 + FP_FPIPE=1 (6 cycles) was dropped: +958 LUT.

## Commands

```
# quick core test (~25 s): new build vs a reference build, same outputs, cycle change
FPRF=1 FP16=0 SB=2 FP_IREG=0 TESTS="gtexf gtexcf vtxf setupf" python3 sim/quick/run_quick.py
SB=2 python3 sim/quick/run_quick.py                       # old programs, SB=2 only
# synthesis (4-5 min) and the packed LUT4 (about a minute)
ATTR=0 FPRF=1 SB=2 FP16=0 FP_IREG=0 syn/host/synth.sh NAME
yowasp-nextpnr-himbaechel-gowin --json syn/build/lutexp_NAME/top.json --device GW2AR-LV18QN88C8/I7 \
  --vopt family=GW2A-18C --vopt cst=syn/host/tangnano20k_hdmi_spi.cst --pack-only | grep LUT4:
# (or /root/runs2/sp.sh-style: synth then pack-only)
# place and route (place ~3-4 min, route ~3 min when run alone)
CST=syn/host/tangnano20k_hdmi_spi.cst FREQ=63 syn/exp_pnr.sh NAME
# whole systems (slow: 5-30 min each)
FPRF=1 SB=2 FP16=0 FP_IREG=0 N=500 python3 syn/host/run_vtx.py
FPRF=1 SB=2 FP16=0 FP_IREG=0 ATTR=0 SHADER=gtexf python3 syn/host/run_setup.py
FPRF=1 SB=2 FP16=0 FP_IREG=0 BAND=1 BHB=3 PP=1 TCTS=3 TCWAYS=1 WARPS=3 FP_LANES=2 LOGIC=1 GEN=1 \
  RF_BRAM_RS=1 RF_BRAM_RT=1 SCENE=many NTRI=400 SIZE=6 SHADER=gtexf python3 sim/raster/run_raster.py
```

yosys's "packed est" moves by several hundred LUT between near-identical builds; use the nextpnr
packed LUT4.

## Update (second session, 2026-12-21): see docs/speed.md section 10

- 63 MHz fixed: board build (FPRF=1 SB=2 FP16=0 FP_IREG=0, ICFILL=1, 10-bit PC) 13,419 packed LUT4,
  BSRAM 44/46, clk_gpu 69.14 MHz routed.
- The program lives in SDRAM (CTRL A=6 pbase, MEMWR); SPI PROG and the program BSRAM are gone.
- PC is 10 bits (BR target {ins[13:12], ins[7:0]}); programs up to 1024 instructions.
- MMD frame rerun with FPRF / SB=2: 0 mismatches, ~66 ms a frame at 63 MHz.
- The first two "not finished" items below are done.

## Not finished / known issues

- FPRF=1 + SB=2 placed at 56.1 MHz (target 63 fails; the user said 50-60 MHz is acceptable, but the
  board PLL is set for 63 MHz). Critical path: s1_ins -> the SB=2 integer interlock (compare with
  the instruction in READ) -> issue select -> ibuf_valid enable. Registering part of the issue
  check, or comparing against s1 one cycle earlier, should bring it back above 63.
- The MMD frame (SCENE=mmd) has not been rerun with FPRF / SB=2 (whole frame ~93 ms before).
- SB=1 board-system setup run did not finish once (hang or slow, never resolved; SB=2 setup passes).
- Band colour / Z buffers use 8 + 8 BSRAM at ~56% each (room to shrink or share).
- FMA on top of FPRF (FMA=0 assumed by SB=2: FMUL in FMA mode has a longer latency).
- Non-blocking LSU (vertex / setup wait on data memory; LDR.F does two accesses per lane).
- 32-bit integer ops (not started).
- The per-band y-table reread (~9% of the MMD render).
- The setup kernel_f is a mechanical translation (217 instructions); a hand-written F version
  (LDR.F for vertices, resident constants) should be much shorter.

## The user's standing rules

- Reply in Japanese.
- 3 warps for now; keep the icache at 128 lines or more; 2 FP lanes; no warp or FP-lane cuts.
- Workflow: packed LUT first, then the quick test, whole-scene runs only at milestones; report the
  LUT number as soon as it exists.
- Don't place the same build again with other settings; place only when LUT changed.
- Push milestones to the fork with Markdown notes; nothing upstream; ask before opening new PRs.
- Heavy shading stays in general shader instructions (no new fixed-function units).

All simulations build with Verilator by default (`brew install verilator`, 5.054) through
sim/vcc (iverilog's arguments) and sim/vrun (stops after SIM_TIMEOUT s, default 900); `SIM=iv` keeps
Icarus. Same cycles and outputs on both: host vertex N=200 KERNEL 34,944; host setup+render 400 tris
KERNEL 165,504 / RESULT 1,177,755 (records, fb identical); run_raster many400 RESULT 313,381 (fb
identical); run_quick, run_fp, sim/run.sh, fpu checks, video. Times: host 400 tris 18.6 s vs 9 min 15 s,
run_raster 28 s vs 4 min 53 s, run_quick 10.9 s vs 25.4 s; the small FP/FPU/run.sh tests are a few
seconds slower (C++ compile).
Test bench changes for this: tb_quick uses xorshift instead of $random (the two simulators' $random
differ) and checks the end 1 ns after the edge (a race with busy), so its cycles moved a little
(gtexf 4,631 / ref 7,991); test settings of tb_quick, tb_fp, tb.v are plusargs (one build per run);
tb_host marks unused program words with 32'hDEADBEEF (Verilator has no x); tb_raster's sdram_busy
counts only after reset.
