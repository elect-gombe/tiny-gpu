# SPIR-V shaders on the 20K board (I32 = 1)

> **2026-12-27 の状態**: この回路は実機で動いています (640x480 の踊りが 30.00 fps。[standalone-20k.md](standalone-20k.md))。下の本文には、実機で試す前に書いた部分があり、大きさやクロックはその時点の値です。今の構成と大きさは [architecture.md](architecture.md) にあります。


The Tang Nano 20K build with 32-bit integer registers and 64-bit instructions runs Vulkan shaders compiled by `tools/shc` ([vulkan-shaders.md](vulkan-shaders.md)): vertex, compute and pixel shaders.
The figures in this file are simulated, from the sources and on the synthesised netlist; what the board did is in standalone-20k.md.

`I32=0`, the default, is the build of [speed.md](speed.md): its tests give the same cycles as before. Its placement has not been repeated with these sources.

## Whole frame

`syn/host/run_spvf.py` draws the MMD model (5,036 vertices, 4,784 triangles, 320 x 240) by SPIR-V programs only:

| step | program | instructions |
|---|---|---|
| vertices | `skin.vert` (bones, light) with one output more, the place in the shadow map; it also puts the vertex on the screen and divides by w (`"screen"` in the state) | 472, of which a warp runs fewer than of the 378 before (the loop over the bones is written out) |
| triangles' numbers | `spv_setup.py`, a compute shader written as a driver would make it from the two shaders' interfaces | 428 |
| pixels | `toon.frag` (texture, shadow map with 4 comparisons, two tints, `fwidth`) | 184 |

The bone matrix is one for all vertices, and the shadow map is made by the host.

Cycles, the frame in four parts (a vertex that two parts share counts twice, so the sum is a little too high):

| | first | compiler of be374f3 | compiler of 85953d9 | now, records in the shared memory |
|---|---|---|---|---|
| vertices | | 2.13M | 1.57M | 1.54M |
| triangles' numbers | | 1.36M | 1.32M | 0.82M |
| pixels | 6.71M | 5.14M | 4.40M | 4.40M |
| all | | 8.63M: 137 ms | 7.29M: 116 ms | 6.77M: 107 ms, 9.3 frames a second at 63 MHz |

The triangles' numbers waited for the data memory (busy 75% of the cycles, an instruction issued in 22%): a pair's 62 stores went through the cache one lane at a time, two cycles each, and its lines back to the SDRAM. Now the records are made in the shared memory of the hand-written setup kernels,
which was idle in SPIR-V programs: two lanes a cycle, and its DMA fetches the pairs' indices and writes the records out beside the program. A record of 64 words takes four of its slots (`rec4` in `dmem_sd.sv`, bit 29 of a launch's second word). The program differs only in where buffers 1 and 2 are,
that word 12 is stored last with a bit that says the record is finished, and that the halves of every other record are exchanged, so that two lanes meet two banks. `dispatch.sv` holds a warp back whose records would be too far ahead of the oldest one. `SLOTS=0` runs the program with everything in the cache.

("first": the pixel shader alone, with the host's numbers; its parts were split differently.)
The vertex records, the triangles' records, the y table and the colours are compared with `tools/shc/sim32.py`: 0 mismatches. Where two triangles have the same depth in a pixel (about 3,000 of 42,000 drawn), the order of drawing
decides; these are left out.

The hand-written programs of speed.md draw a motion frame of the same model with toon light, outline and a shadow on the floor in about 1.2M cycles (another pose, so only a rough comparison). The difference is the price of ordinary instructions for vertex fetch, texture filtering and the matrices,
which that build does with units of the circuit or leaves out.

### A pixel shader for the raster unit's own texture

`PS=cel3d` draws with `cel3d.frag` instead, which the compiler (vulkan-shader 6fbd8aa) turns into TEX, SHADE and EMITRZ: 33 instructions. Both frames undivided, so not to be compared with the sum of four parts above:

| | `toon.frag` | `cel3d.frag` |
|---|---|---|
| instructions | 184 | 33 |
| vertices | 1.21M | 1.21M |
| triangles' numbers | 0.80M | 0.77M |
| pixels | 3.73M | 1.06M |
| all | 5.74M: 91 ms | 3.03M: 48 ms, 21 frames a second at 63 MHz |

0 mismatches in the whole frame from the sources, and in a sixteenth of it on the synthesised netlist. The picture is simpler: the nearest texel instead of four blended, a shadow map of 52 x 56 texels with one look-up (steps at the shadow's edge), SHADE's fixed colours for the shade,
no tints and no discard. Vertices and triangles' numbers are now two thirds of the frame. While it draws, an FP instruction is issued in 46% of the cycles, another in 10%, and the SDRAM is taken in 48%.

### Launches without the host

Between two launches nothing ran for about 17,600 cycles: the host sent six registers and sixteen constants over SPI and asked for the end. 31 launches a frame lost about 550,000 cycles so. Now

- a launch has up to 1,020 threads (the count's wire in `band_host_system.sv` had 8 bits, the rest had 10 already), and the triangles' numbers up to 512 pairs, for which region 2 has room: 11 launches (`TMAX=1008,512`);
- the launch list of the hand-written programs can carry the constants: bit 1 of a descriptor's first word says that 16 words more follow (`spi_host.sv`). About 1,900 cycles between two launches are left. `LIST=0`: launches by the host.

`FMULI rd, fs, ft`, FMUL with bit 5 set, gives the product as a 16-bit integer, by FMAI's converter: `cel3d.frag` has 28 instructions instead of 33.

`cel3d.frag`, the frame undivided, 0 mismatches (from the sources; the netlist is checked under "Size and clock"):

| | before | FMULI | larger launches | launch list |
|---|---|---|---|---|
| vertices | 1.21M | 1.21M | 0.95M | 0.87M |
| triangles' numbers | 0.77M | 0.77M | 0.68M | 0.58M |
| pixels | 1.06M | 0.88M | 0.88M | 0.88M |
| all | 3.03M | 2.87M | 2.51M | 2.34M: 37 ms, 27 frames a second at 63 MHz |

### Matrices first

`palette.comp` blends the bones and multiplies the matrices once for each bone or pair of bones that the model uses, `skinned.vert` only applies them (compiler and shaders: vulkan-shader 812e448; the default of `run_spvf.py`, `VS=skin` is the shader before). The vertices come into the shared memory and their records leave it by its DMA,
like the triangles' records. Circuit: `dmem_sd.sv` also takes a 32-bit store at halfword 24 for the end of a record of one slot. `POSE=file` draws a frame of a motion.

`cel3d.frag`, the frame undivided, 0 mismatches (matrices, vertex records, triangles' records, y table, pixels; from the sources):

| | `skin.vert`, resting pose | resting pose | a dance frame: 125 bones, 369 matrices |
|---|---|---|---|
| matrices and vertices | 0.87M | 0.21M | 0.41M |
| triangles' numbers | 0.58M | 0.57M | 0.60M |
| pixels | 0.88M | 0.88M | 0.98M |
| all | 2.34M: 37 ms | 1.69M: 27 ms, 37 frames a second at 63 MHz | 2.02M: 32 ms, 31 frames a second |
| all, the y table's walk skipping chunks (`SKIP = 1`) | | 1.65M: 26 ms, 38 frames a second | 1.97M: 31 ms, 32 frames a second |
| **all, the vertices kept on the chip (`RING=1`, below)** | | **1.40M: 22 ms, 45 frames a second** | **1.64M: 26 ms, 38 frames a second** |

Not in these numbers: sending a frame's bones to the board, and the shadow map, which the host makes.

### What is busy

`XPX="-DBW -P tb.SIMT=600000000"` prints it (`KERNEL BW`, `KERNEL US`, tb_host.v). Per cent of the cycles; the SDRAM on a quarter of the frame, without scan-out (about 4% more), the rest on an eighth:

| | FP instruction issued | other instruction | none | data memory busy | SDRAM moves data | SDRAM taken |
|---|---|---|---|---|---|---|
| vertices | 16 | 13 | 70 | 54 | 13 | 24 |
| triangles' numbers | 11 | 19 | 70 | 56 | 28 | 42 |
| pixels | 27 | 48 | 25 | 40 | 16 | 21 |

So bandwidth is not what holds this frame up, though 60 frames a second drawn this way would need all of it (about 4 MB a frame of 252 MB/s). Of the 77 integer instructions among the 185 of `toon.frag` about 51 fetch and blend the colour texture's four texels.
(Counted before the launch lists; a warp slot had no warp a third of the time in the first two stages, which was the host.)

What the triangles' numbers wait for (`KERNEL DS`, an eighth of the dance frame): lines read into the data cache 33% of the cycles, reads that hit 26%, stores to the shared memory 12%. The vertices' records lie 64 bytes apart and use 32, so only every other line of the cache serves them; but an index that uses them all
would read 5,623 lines instead of 5,795 (computed from the triangles' order), as each of the 5,036 vertices has to be read once. Left as it is.

While the pixels are drawn no warp runs in 13% of the cycles (`KERNEL RS`: the raster unit's band control by state). Half of that was the walk through the y table: for each band of 12 lines all of the 2,656 pairs' words were read. With `SKIP = 1` the first band's walk notes
the first and last band of every 32 pairs, and the later ones leave out what does not reach them. A dance frame:

| | pixels | whole frame | cost |
|---|---|---|---|
| before | 976,128 | 2,017,051 | |
| `SKIP = 1`, taken | 925,008 | 1,965,931 (-2.5%) | 4 LUTs, 20 ALUs, 31 registers, a BSRAM (45 of 46) |
| and two quads waiting (`QF = 2`), not taken | 919,968 | 1,960,891 | |
| two quads waiting alone, not taken | 973,680 | 2,014,603 | |

The hand-written toon frame (`toon32`) gains more, as its pixels take less: drawing 565,728 -> 485,232 cycles (-14%), the whole frame -6.6%. The netlist (Gowin's synthesis) has no mismatch in a sixteenth of the dance frame and in `toon32`; placed and routed on the Mac: 72.7 and 69.4 MHz, no violation in either run.

What is left without a warp, 82,541 cycles (8.9% of the pixels' time, 4.2% of the frame), by what comes next: a record's request not yet taken by the SDRAM 33,023, its words on the way 4,678, the edges' start values 13,327, records here but not taken 7,848, a triangle scanned whose quads are empty or hidden 10,120, no hit found
yet 6,199, the Z clear and a band's end 3,234, the rest 4,112. No single cause is worth a circuit. Four records ahead instead of two (`RQ = 4`): 1,977,307 cycles, 0.6% slower, not taken.

### The vertices stay on the chip

From the compiler's side (vulkan-shader 5bdb888; its rules 21 to 23 in `docs/fast-shaders.md` there). A third of the time in the triangles' stage was the wait for vertices from the SDRAM. Now the vertex records (5 words) stay in the vertex memory, which is the texture cache's block RAM, idle while kernels run:
a ring of 4096 halfwords, vertex and setup launches in turn (14 turns), the vertices along the mesh. All of them end before the first pixel. The place in the shadow map comes from the plane of 1 / w and no longer from the vertices; MIN and MAX of 16-bit numbers are one instruction.
Circuit (`dmem_sd.sv`): 32-bit loads and stores in the vertex memory at addresses with bit 14 set, both ports for one lane.

| whole frame, 0 mismatches | before | after |
|---|---|---|
| dance frame | 1,965,931 | 1,643,419 (-16%): 693k up to the triangles, 921k pixels |
| resting pose | 1,651,291 | 1,398,331 (-15%) |
| `toon.frag`, a sixteenth of the dance frame | 939,067 | 907,867 (-3.3%) |

Checked with Gowin's netlist: a sixteenth of the dance frame and `toon32`, 0 mismatches; the hand-written programs take the same cycles as before. Synthesis: +162 LUTs in all, 40 of them in `dmem_sd`; no memory. Placed and routed on the Mac: Logic 13,893 (67%), BSRAM 45 of 46, 71.0 and 71.8 MHz, no violation in either run.

Tried, not taken: cache lines of 64 bytes with the vertex records packed 32 bytes apart. Alone it made the dance frame 1,892,203 cycles (-3.8%) for 53 LUTs in `dmem_sd`; on top of the vertices on the chip the frame is slower (1,652,779).

## What was changed

| | logic cells | effect |
|---|---|---|
| 28 numbers a triangle are constants of the pixel shader (CTRL bit 5) instead of 12 | +257 | toon: 275 -> 250 instructions, 951k -> 762k cycles in a scene of 8 pairs |
| data cache 8 KB instead of 2 KB (`IX = 8`; three more block RAMs once it was built right, see below) | +142 | whole frame of a sixteenth of the model 1,024k -> 885k |
| `sim/sched32.py`: order of the instructions in a block | 0 | pixels 11% fewer cycles |
| texture sizes known when the program is made (`"size"` in the state) | 0 | toon: 250 -> 224 instructions |
| pairs without a pixel's centre in their box get no record (648 of 2,656) | 0 | the numbers: 2.12M -> 1.72M |

Fixed: a warp whose lane 0 waited in a branch could hold itself back for ever (`far_v` in core_pipe_wide.sv took that lane's address).

The pixel stage now issues an instruction in 89% of the cycles, so it only gets faster with fewer instructions. The other two mostly wait for data: a record of 256 bytes a pair, matrices read from SDRAM by every warp.

## Size and clock

Gowin EDA, GW2AR-18:

| | Logic | BSRAM | clk_gpu |
|---|---|---|---|
| 28 numbers, 2 KB cache, placed and routed (its netlist was not simulated, so its edges may be wrong too) | 16,087 (78%) | 43 of 46 | 73.4 MHz, no violation |
| (wrong) with the 8 KB cache, before the reduction below, placed and routed | 16,341 (79%) | 43 of 46 | 67.6 MHz, no violation |
| (wrong) made smaller (commit bfe4ca2), placed and routed | 14,463 (70%) | 43 of 46 | 68.9 MHz, no violation |
| (wrong) the second round (commit 477f6ad), placed and routed | 13,588 (66%) | 43 of 46 | 65.5 MHz, no violation (one of 11 runs) |
| corrected: the 8 KB cache whole, the edges right, with the changes from the 138K build and the cache's valid bits, below; placed and routed on a Mac alone (`syn/gw2a/place/README.md`) | 13,655 (66%) | 44 of 46 | 69.9 MHz, no violation (one of four runs; the others miss by 0.3 to 0.5 ns in one or two places) |
| records in the shared memory, launch lists with constants, FMULI, vertices by the DMA, and the multipliers' operand from the registers outside (`areg.py`, below); on the Mac | 13,703 (66%) | 44 of 46 | 74.5, 72.3, 72.3 and 69.8 MHz: no violation in all four runs |

63 MHz is needed. CLS 80% (87% before the reduction), registers 7,117. (The logic cells in the table further up are from synthesis alone.) The placement was searched by an annealer outside this repository, every cell held in its place, and routed by Gowin's tool.
Before the register file was read at the edge between, whether it passed depended on the seed: one of three had no violation (before the reduction one of five). All violations are between the two clocks, from the instruction buffer and the issue logic to the address of the register file that runs at twice the clock
(slack 0.683 ns in the build that passed, -2.482 and -4.941 in the others); within clk_gpu all had about 1 ns to spare. That path should be shorter before the circuit grows further. 

In the last row synthesis gives 56 LUTs, 16 ALUs and 8 registers more than before the launch lists, FMULI and the vertices' DMA. Eight runs of the two circuits before it (without `areg.py`) all failed, in one to nine places, by 0.004 to 2.1 ns, always from the register file (read half a cycle before) to the integer multipliers: the synthesis had put
a copy of the registers `s2_rs` into the multipliers' inputs, so the value had to get there in that half cycle. `syn/gw2a/place/areg.py IN.vg OUT.vg` connects the multipliers to the registers that are there already, 128 bits, after checking that each has the same input, clock and enable; no cell is added. That way has 1.8 to 3.3 ns to spare now.
Since then the source says so itself (`mul_a` in core_pipe_wide.sv, `syn_keep`), so `areg.py` is only for older netlists: the same numbers of cells; the first run routed has no violation (70.1 MHz); the netlist has no mismatch in a sixteenth of the dance frame and in `toon32`.

**The rows marked (wrong)** were built with a data cache whose memory had a quarter of its words: `ram_be2` names one block RAM of 512 words for Gowin's synthesis and cut the 11-bit address of the 8 KB cache to 9 bits, so lines overwrote each other.
The simulations from the sources have an array there and all passed; the synthesised netlist, simulated for the first time with I32 = 1, stopped or drew a wrong picture. Their logic and clock are about right, their block RAMs are not (46 are needed as they stand, not 43), and they do not work on a board.
`ram_be2` now builds 1024 and 2048 words too and stops the synthesis beyond that. `NET=cells syn/host/sim.sh` (`k...` in `sim/check.sh`) runs the sources with Gowin's models of the cells they name, which shows such a fault in minutes.
A second fault was in the netlist alone: Gowin's synthesis (V1.9.12.04) made one RAM of the arrays `h_e0`, `h_edx` and `h_edy`, registers of that, and loaded `edx[1]` from `h_e0[1]`, so one edge of every triangle was wrong. Each edge now has registers of its own (12 LUTs more).
`syn_ramstyle="registers"` does not help, nor do packed arrays. So the netlist of a new build should be simulated: `NET=net.vg NETVL=1` takes ten minutes for a frame of the toon shader.

The 8 KB stay: with 4 KB a sixteenth of the frame takes 3.8% more cycles, with 2 KB 12.2%. Two block RAMs came back for next to nothing: the two stacks of the branches are read and written at one place, so they share one block RAM (its halves have their own write enables), and the host's buffer of 8 words is in LUT RAM: 44 of 46.

The synthesised netlist of the last row but one, simulated with Gowin's cell models, has no mismatch in: the toon shader on 24 pairs (76,800 pixels), ten launches of the compute shaders, a sixteenth of the whole frame from vertices to pixels (with the programs of both compilers), and the hand-written toon frame with TEX, outline and floor shadow (`toon32`, new in `sim/check.sh`). No board has been run.
The newer netlist (last row), before `areg.py`: an eighth of the dance frame and `toon32`; after it: a sixteenth of the dance frame. No mismatch.

### Made smaller, with every instruction kept

Synthesis alone: Logic 16,173 -> 14,406 (-11%), registers 7,529 -> 6,877, BSRAM 43 -> 43, six multipliers fewer. The whole frame takes 0.7% more cycles. Nothing was taken out of the instruction set: TEX, the texture cache,
the 16-bit instructions, the shared memory and its DMA are all there. Each step was synthesised on top of the ones before (a run is good to about 60 cells, so the small ones are rough).

| | Logic | cycles |
|---|---|---|
| one decoder where an instruction arrives, its result kept beside both buffers (`pdec`, `nbd`) | -210 | 0 |
| the data cache's tags in a block RAM, read with the address being picked (`TAGM`) | -473 | 0 |
| one way through the LSU: every op by its first register (`STQ`), and the instructions' words in a LUT RAM, two places a warp (`iram`); not measured apart | about -640 | 0 for pixels, +0.5% for vertices |
| one reciprocal unit for the four lanes, a thread a cycle (`RCP1`) | -251 | +0.8% for pixels |
| the quad queue one entry deep (`QF`), box ends found by comparing (`BOXEQ`), the y table read whole for every band (`SKIP = 0`, a BSRAM less; back since, see above), the host's buffer in a block RAM | about -190 | 0 |

A second round, from what was found on the 138K build (Logic 14,406 -> 13,763, registers 6,877 -> 6,918, BSRAM 43; the whole frame 0.1% faster):

| | Logic |
|---|---|
| the LSU's circuit for a second word, which never comes with even addresses (`EVF`): the synthesis did not see that by itself | -216 |
| one converter to FP32 where a quad starts instead of two, a quad starts a cycle later (`PF1`); a pixel's place in its quad is ORed in, not added | -155 |
| the register file's two write ports by where a result comes from (WB, TEX, loads, preload / the FP unit), not by integer and F (`UW`) | -272 |

Tried and left out: one register write port for integers and F together (pixels 6.5% slower for almost no cells), a hit queue of 16 instead of 32 (3% slower).

### From the 138K build, and what the free space is good for

Simulated on a quarter of the frame (2,525,867 cycles), cells from synthesis alone:

| | Logic | BSRAM | cycles | |
|---|---|---|---|---|
| the register file is read half a cycle after the issue, from addresses in registers (`rf_u2x.sv`); LDC takes a cycle more; comparisons of register numbers and tags from LUTs (`eq_l`) | +104 | 0 | 0 | in: no path from the issue logic to the register file any more, the one all violations came from |
| a valid bit for each word of a cache line, in the unused half of the tags' block RAM: a store that misses does not read the line | -65 | 0 | the whole frame in four parts: vertices -10%, triangles' numbers -21%, all -6.5% | in |
| dual issue: an FP instruction beside another warp's, if the two read two registers at most | 600 or more (estimate) | 0 | -1.9% | out |
| dual issue with four register reads | 600 or more (estimate) | +8 | -6.8% (pixels -13%) | out for now: the block RAMs would have to come from small memories moved to LUTs |
| 8 warps | +1,399 | 0 | -2.9%; with kernels on all 8 only -0.4%, vertices 5% slower | out |
| 6 warps | +714 | 0 | -1.1% | out |

Of the cache's misses in the vertex and triangle stages two thirds were stores, and half of those lines were written in full afterwards. More warps do not help there: the stages are limited by what the memory delivers, not by its latency.

Block RAMs that hold little: the host's buffer (8 words), the quad queue (2 x 64 words), the texture cache's tags (2 x 64), the reciprocal table (128). About 700 LUTs would free six.

## Tiles, and a picture of any size (`TILE = 1`)

640 x 480 pixels really drawn, and a circuit that does not know the picture's size. Bands of 12 lines are 320 pixels wide because the block RAMs of a band are; with twice the pixels a line a band would have 6 lines, and every triangle would be fetched for twice as many bands.
Tiles of 64 x 64 pixels use the same block RAMs (1024 words a bank, `{y[5:1], x[5:1]}`, so the address needs no adder) and nothing in the raster unit depends on the width any more. `TILE = 0` is the circuit as before.

**Size**: register 2 of the raster unit, `{17: the table's words have columns, 16: 512 words of SDRAM a line (0: 256), 13:8 last line of the last row of tiles, 7:4 rows of tiles - 1, 3:0 columns - 1}`, up to 1024 x 1024 (`frame_size` in `run_setup.py`). After a reset it is `FB_W` x `FB_H`.

**Which tiles**: the y table's word had room. With bit 17 it is `{max y - 8 [15:10], max x - 8 [15:10], depth class, min y [15:10], min x [15:10], 0000}`, made by the setup program; without the bit (the hand-written setup programs, unchanged) a pair is looked at in every tile of its rows, right but slower. The notes on 32 pairs (`SKIP`) hold columns, too.

**Tiles without a triangle** (33 to 37 of 80 in the dance) are not cleared and not drawn. They wait in a list of 16, and the write-out sends the buffer that is not being drawn, which is clear, when it has nothing else to do.

**Screen**: always the 640 x 480 timing; a 320 x 240 picture is doubled. Which one goes with the frame's address: CPU word 134, `[4:0]` address / 65536, bit 5 640 x 480. The scan-out's ring has 8 pieces of 128 screen pixels.

Two things in the programs came with it, for both sizes: the setup program gives triangles that show their back no area (`CULL=1`; all materials of this model that are drawn are one-sided; 4,334 triangles with pixels become 2,354), and the pairs of a launch are ordered so that the four of a warp look the same way (`FACING=1`, by the resting pose).
`PS=celshadow` is `cel3d` with u, v and the shadow's place interpolated without the division by w (20 instructions instead of 28): not the same picture: 13,538 of the 107,099 pixels drawn differ, 1,860 of them by more than 2 of 31 steps of a colour, 361 by more than 6.

A dance frame at 640 x 480, `PS=celshadow`, from the sources, 0 mismatches in matrices, records, y table and 307,200 pixels:

| | cycles | at 63 MHz |
|---|---|---|
| bands of 6 lines, `cel3d` | 3,480,960 | 18.1 frames a second |
| bands of 6 lines, `celshadow` | 2,870,976 | 21.9 |
| and no back faces | 2,108,208 | 29.9 |
| **tiles** | 2,062,944 | 30.5 |
| and pairs ordered by the way they look | 2,055,024 | 30.7 |
| and two texture requests at once (`TEXQ = 2`), not taken: 169 LUTs, 129 registers | 1,993,680 | 31.6 |
| that and a queue of 2 or 4 quads instead of 1 (`QF`), not taken | 2,005,632, 1,998,432 | |

Shorter programs from the compiler's side (vulkan-shader c6b28b3, its rules 24 and 25): matrices of 64 bytes instead of 128 (`palette64.comp`, `skinned64.vert`), and a pixel shader that leaves out the shadow's lookup where all four pixels are dark (13 instructions instead of 22, `CMP` and `BR` of the circuit as it is). The same frame, `TEXQ = 1`, 0 mismatches:

| | matrices, vertices, setup | drawing | whole frame | at 63 MHz |
|---|---|---|---|---|
| **`celshadow`** | 660,240 | 1,111,344 | **1,773,072** | 35.5 frames a second |
| `cel3d`, with the division by w | 602,496 | 1,598,352 | 2,202,336 | 28.6 |

Reckoned for the 121 frames from their quads: `celshadow` 1.58M cycles on average, 1.83M at most, all within 1/30 s; `cel3d` 1.92M and 2.29M, some 2 frames in 121 late.

This frame has 55,655 quads of pixels; the 121 frames of the dance have 45,956 on average, 39,191 to 58,673.

Size (Gowin's synthesis, Standard edition, with the CPU): 12,205 LUTs, 1936 ALUs, 7653 registers with bands of 12 lines for 320 x 240; **12,151, 2000, 7680 with tiles**, 46 block RAMs both. Placed and routed on the Mac: Logic 71%, 74.8 and 74.5 MHz for 63, no violation.
Tests: `sim/check.sh kspi32 spi32 small32 spi setup vtx` with `TILE = 0` and with `TILE = 1`, `toon32 selfx` with `TILE = 1`: 0 mismatches. With the bit for the screen's period and the shorter shaders: 12,170 LUTs, 2001 ALUs, 7681 registers. On the board 121 frames run at 30.00 frames a second: `docs/standalone-20k.md`, "640 x 480".

## What does not run

- `groups.comp`: barriers across warps and atomic operations have no instruction in this circuit.
- `layout.comp` has not been run here: its work group does not fill the warps.
- A launch has at most 1,020 threads, a program 1,024 instructions; more than 512 do not fit the instruction cache at once.

## Tests

```bash
python3 syn/host/run_spvf.py                  # the whole frame; PART=0/4: a part, to run side by side
python3 syn/host/run_spv.py                   # toon.frag alone with random pairs; SCENE=mmd: with the model
python3 syn/host/run_spvc.py                  # vertex and compute shaders, single operations, random programs, each a launch; WHAT=whole,ops,randoms SEED=1
sim/check.sh small32 spi32                     # the hand-written shader with TEX on the I32 build
python3 sim/i32/run_i32.py                    # the core alone with random integer programs
```
