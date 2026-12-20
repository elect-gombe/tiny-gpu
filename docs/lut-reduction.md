# LUT reduction for the band HDMI build (Tang Nano 20K)

Goal: LUT4 <= 70% (<= 14515 of 20736) after packing, keeping WARPS=3, T=4 threads and,
if at all possible, FP_LANES=2.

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

Rule of thumb from FP_LANES 2 -> 1: one yosys LUT is about 1.3 packed LUT4 slots
(-1552 yosys -> -2026 packed). So 76% -> 70% needs about -1300 packed, about -1000 yosys.

RCP=0 and LOGIC=0 drop features (FRCP is used for perspective-correct texturing), so
they are not used. Constraint (user, 2026-12-21): keep a minimal general-purpose ISA —
integer add/sub/mul, AND, OR, SHL, SHR, compares/branches, all FP ops and FRCP.
Cheaper implementations are fine (e.g. one frcp shared by the two lanes); only
specialised ops (e.g. CSCALE) may become optional behind a parameter.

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

(filled in below as they are measured)
