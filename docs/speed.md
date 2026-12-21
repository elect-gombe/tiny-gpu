# Speeding up the PR #9 host build (branch `speed`, on top of `lut-reduce`)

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

## Next: triangle setup on the GPU (removes ~1.3 s of SPI per frame)

The SPI setup per triangle is now the whole frame time. Plan: a GPU kernel reads the
transformed vertices (sx, sy 12.4, depth) written by the vertex kernel, the index buffer
and UVs from the dmem_sd window, and writes the ATTR=0 records and y-table words straight
to SDRAM. Needs a "set triangle count" register in band_ctl, probably a kernel-settable
dmem_sd base or more regions (windows are 32K words), a Python model of the kernel
arithmetic, and a tb_host test. Target: ~50 ms per frame for model1052.
