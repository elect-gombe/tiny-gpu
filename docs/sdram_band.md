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

`syn/fpga_band_hdmi.sv` + `syn/band_system.sv` (4 warps, 2 FP lanes, raster with
texture cache and band rendering, HDMI scan-out from SDRAM): LUT4 about 94% of the
20K after packing. Timing results are added below when place and route finishes.

## Next ideas

- Mipmaps (removes overfetch on minified textures).
- Answering hits while a fill is in progress, deeper miss queue.
- Spreading consecutive tiles across banks to overlap activates.
- Fewer LUTs so the band build has margin on the 20K.
