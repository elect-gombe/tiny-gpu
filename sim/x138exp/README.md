# 138K: experiments in simulation

Small programs that change a copy of the circuit's sources for an experiment, and what came out. Nothing here is synthesized with the circuit except where it says so. Run them on a copy.

- `dcm.py` a model of the data cache: one word a cycle, a 16-byte row, or banks; blocking or going on during misses. `nb_core.py`, `nb_cache.py`: the core and cache that go on. `nb_tb.py`: random test
- `recorder.py`, `units.py`, `table_walk.py`, `follow_pixel.py`: counters for the test bench (warps, threads, units; the walk of the triangles' table; all that is drawn on one pixel)
- `ddr_knobs.py`, `narrow_path.py`, `warps.py`: memory delay and width, number of warps
- `rgb565_ops.py`: MOD565, HADD565 in `core_pipe_wide.sv`, `fpu32r.sv`. `px8_tb.sv`, `rgb565_scene.py`, `mmd_ps_new.s`: their test and the drawing program with them

## Results (2027-01-01; cycles of a figure's frame, of a window's move)

| | figure | window |
|---|---|---|
| as it is (16 lanes) | 1,780,232 | 573,558 |
| goes on during misses, one word a cycle | 1,526,917 | 482,763 |
| and 4 turned banks, choice in a register | 1,309,808 | 461,434 |
| and MOD565, HADD565 | 1,177,454 | 461,434 |

- 16 warps: about 1 % after the banks. More misses at once: 1 to 3 %. DDR3 at half its width: below 1 %
- MOD565, HADD565: about 50 LUTs a lane in a synthesis of px8 alone. 60,000 random operations right, with the DSP's own simulation model too
- A light value below the table's margin reads a texel beside the table, before and after the new instructions: one wrong pixel in a frame

## The triangles' setup: what does not help, and what does a little (2027-01-01, simulated only)

MMD frames 245 / 160 / 90, new drawing program, non-blocking cache with 4 turned banks: 1,177,454 / 1,325,678 / 1,129,343 cycles. The setup (`mmd_setup`) is 400,861 / 401,123 / 423,785 of them. All pictures below: 0 or 1 pixel of 307,200 unlike.

- **Fewer instructions: no gain.** By hand 420 -> 406: +0.2 / 0.0 / +1.1 % of the frame. By the compiler 420 -> 410 (light's setup 175 -> 167): +0.5 / +0.2 / +1.1 %. The setup waits for memory, not for instructions.
- `shc_rules.py DIR`: the compiler's rules (k138.py, bits.py in DIR): the sign of a 16-bit minimum / maximum that cannot be negative is not spread again; what only the AND of two upper halves would read is not read; bits that go into an F register only for a comparison with a positive number are compared as integers; `(short)x < n` is compared 16 bits further up. `shc_rules_test.py TOOLS 147` (SEED=..): 62 small programs, 1,023 inputs each, 3 seeds, 0 wrong, 652 -> 573 instructions in all. The compiler's own tests: cpp and programs pass; spv has the same number of failures (4) with and without the rules.
- **Only the visible pairs, packed 16 to a warp** (`setup_two_passes.py`, `setup_two_passes_scene.py`; the list is made beforehand, as an instruction that numbers them would): heavy parts 814 -> 470 warps, but the setup takes 448,259 instead of 400,861 cycles (245): frame +4.1 / +3.6 / +4.9 %. Each visible pair with a texture reads and writes about 42 words, and that is what it costs. So no such instruction.
- **Memory ops that overlap** (`nb_lap.py` then `nb_lapc.py`, after nb_core.py): the op behind takes what the cache has for lanes that are done with the first. Two stores of one warp too, three ops on their way: -2.4 / -2.3 / -2.5 %. The op behind must not keep one that was put aside from coming back: its lines stay locked, the miss queue is full and the frame gets 33-41 % longer (seen in the first two forms, with and without fetching of its own).
- 8 misses and 4 places for ops put aside: -2.9 %; with the overlap -4.5 %; with 4 victim lines too -5.8 % (245 only).

## A second, narrow instruction a cycle: the most it could bring (2027-01-01, simulated only)

`narrow_pairs.py` counts on a run with one instruction a cycle (4 cache banks, new drawing program). Each narrow instruction can save at most the one cycle in which it goes today, and only if another warp can go in the same cycle (`iss_rdy`, its unit is free too). Nothing was built, so these are upper bounds, in % of the frame:

| the second instruction may be | MMD 245 | 160 | 90 | window |
|---|---|---|---|---|
| a branch, a join or the end | 4.3 | 4.9 | 3.8 | 11.3 |
| also a constant into a register | 10.0 | 11.0 | 10.4 | 27.3 |
| the same, drawing only | 6.0 | 7.5 | 6.2 | 27.3 |

The kernels wait for memory: 2 to 3 % fewer instructions in the setup gave nothing, so the last line is nearer to the truth for MMD. `DUAL` of core_pipe_wide.sv (an FP instruction beside another one) is not for today's form: it is written for RF2X = 1 and switches the pixel instructions off.

## The list's walk: notes before the first tile (list_notes.py)

`list_probe.py` counts, while a picture is drawn, the cycles in which no warp runs, and what the list's side waits for. In an MMD picture (14,336 pairs)
two waits stood out:

- The first tile's walk reads the whole table, one pair a cycle with a pause after every 32: 26,300 cycles in which the whole GPU stands still, about 2 % of a picture.
- Every later tile looks through the notes (one for 32 pairs, four in a row) at a row in three cycles: 337 cycles for a tile with nothing in it.

`list_notes.py band_ctl.sv NT SP` changes both:

- NT: before the first tile the table is read through the records' port (four words a beat, nobody uses it then) and only the notes are made, four pairs a cycle.
  Then the first tile skips like all others. Not for lists of fewer than 128 pairs or 16,384 and more, nor for groups of passes: those go as before.
- SP: the rows of notes are looked up one a cycle; the answers come two cycles later with their row's number. Groups of passes have it too.

Cycles of a whole picture (simulated; u61 with four cache banks and MOD565 / HADD565):

| picture | before | NT | NT + SP | |
|---|---|---|---|---|
| 245 | 1,177,454 | 1,154,744 | 1,143,119 | -2.9 % |
| 160 | 1,325,678 | | 1,287,570 | -2.9 % |
| 90 | 1,129,343 | 1,110,220 | 1,102,910 | -2.3 % |
| window | 461,434 | | 461,434 | 0 |

MMD by way of Linux's driver, the picture's own draw (245): 601,238 -> 572,321. SP alone: 245 -0.8 %, 90 0.0 %.

Checked: the same number of hits and the same pictures (one known pixel of equal depth in 245) for the four above, two demos, the desktop (groups of passes) and
Linux's MMD; lists cut to 127, 128, 129, 161, 4,095 and 14,333 pairs. A first version had the notes a cycle late: 92 hits were missing and 171 to 306 pixels differed.

Size: about 440 LUTs and adder cells and 200 flip-flops for NT, 60 and 20 for SP (yosys, the added parts alone, so only an estimate); no block RAM, no DSP.
Not synthesized with Gowin, not routed, not on the board.

## On the newest source (small cache of four banks, BK = 4, NT in it): where it waits now, and three experiments (2027-01-01, simulated only)

**The rows of notes again, without a comparison behind the notes' answer (list_rows.py).** Which chunks of a row count and whether it is the last row is worked out a cycle before,
in registers; nothing is compared with `wtri` or `wn` any more after the notes' answer. 245 1,180,542 -> 1,171,262 (-0.8 %), 160 1,330,248 -> 1,325,698 (-0.3 %), 90 1,142,390 -> 1,137,753 (-0.4 %), window the same.

**What the one load/store unit does (lsu_wait.py), 245, cycles:**

| | instructions | answers | before the first answer | between answers | lines missing, queue of misses full | the rest |
|---|---|---|---|---|---|---|
| vertices, loads | 15,980 | 46,520 | 87,538 | 9,277 | 28,263 | 29,394 |
| setup, loads | 11,613 | 81,746 | 81,064 | 9,982 | 25,622 | 24,595 |
| setup, stores | 16,444 | 61,110 | 84,967 | 39,104 | 9,079 | 10,837 |

With four banks the misses are no longer the biggest wait: it is the start of every memory instruction (4 to 5 cycles each), because the lanes of the next one are chosen only when it has moved into Q.

**The next instruction's lanes chosen ahead (early_choice.py EC).** While Q only waits for answers the cache chooses the first lanes of the op behind it. EC = 1: two cycles less a start; EC = 2: they go on to the RAMs in the cycle in which Q changes: three.
A model for simulation: it looks into the core by name, and it has not been looked at for timing (EC = 2 puts `q_free` in front of the RAMs' addresses).

| picture | with list_rows | EC = 1 | EC = 2 |
|---|---|---|---|
| 245 | 1,171,262 | 1,130,746 (-3.5 %) | 1,123,560 (-4.1 %) |
| 160 | 1,325,698 | 1,290,118 (-2.7 %) | 1,273,945 (-3.9 %) |
| 90 | 1,137,753 | 1,094,589 (-3.8 %) | 1,084,434 (-4.7 %) |
| window | 461,947 | 461,122 (-0.2 %) | 460,680 (-0.3 %) |
| knot (base without list_rows) | 236,489 | 233,840 (-1.1 %) | 236,188 (-0.1 %) |
| terrain (base without list_rows) | 247,173 | 252,890 (**+2.3 %**) | 238,048 (-3.7 %) |

Same hits and pictures everywhere, but for one pixel in 245 with EC = 1. Lists cut to 127, 128, 129, 161, 4,095 and 14,333 pairs are right too (EC = 2 with list_rows).

Other knobs, 245: 4 places for ops put aside instead of 2: 0.0 %; that and 8 misses instead of 4: -2.4 % (window -0.7 %); 4 victim lines besides: nothing more. `PD = 1` (the bank from a register): +4.0 %.

**Two 16-bit numbers in a word (half_loads.py): what it could save.** The programs leave the second word of a pair out and spend one ALU instruction instead. Timing only: the picture is wrong, so only the time of the changed stage is used, and the setup was measured with the right vertices.
Packed: the bones' turns (not their shifts), x and y of a place, the texture's slopes. A vertex loads 20 words instead of 29, a textured pair of triangles stores 4 fewer.

| cycles | 245 | 90 | 245 with EC = 2 | 90 with EC = 2 |
|---|---|---|---|---|
| vertices | 221,692 -> 202,421 | 220,385 -> 203,180 | 210,743 -> 195,052 | 210,768 -> 199,578 |
| setup | 423,811 -> 413,190 | 456,914 -> 442,834 | 390,605 -> 378,201 | 417,989 -> 405,387 |
| together, of the picture | -2.6 % | -2.7 % | -2.5 % | -2.2 % |
| vertices, two whole words a load (bound) | 179,266 | 178,554 | 177,106 | 177,555 |

Not looked at: precision, the size of the instruction, and the record's new form, which the drawing side would have to read. Two whole words a load (two registers written) needs no new form of the data and loses no precision;
its bound is -3.0 to -3.7 % of the picture from the vertices alone. The second word is free in this bound, so the real gain is smaller.

**Two whole words a load and a store, 64 registers (pair_load.py, pair_store.py, fregs32.py, regs64.py; programs: pair_vs.py, pair_setup.py, pair_ops.py, pair_scene.py).**

- `LD2 rd, [..]` / `ST2 [..], rt`: two words, rd (rt) even and the next one, from an address of 8 bytes. They lie in two neighbouring banks at the same row of the same line: one look at the tags, so two lanes' pairs a cycle. A load's second word goes to the registers one cycle later through the same port; a store reads its second word in one more READ cycle, in which nothing issues.
- 64 integer and 64 F registers a thread (RB = 6). One half of the register file's block RAMs is empty today, so this needs no block RAM. The sixth bits: 40, 41, 42 (32 .. 38 belong to the pixel instructions); with a number in 63:32 they are 15 (rd) and 16 (rs); ST: 26 (rs), 25 (rt).
- fregs32.py, a change of its own: F registers keep all 32 bits (they lost the lowest 6), so integers can live there. The FP unit itself still takes those 6 for 0. MIN16 and MAX16 can take an F register as their second operand (ins[5], in pair_load.py); I32 instructions could before. Checked with the constants 8 and 16368 in F registers: the same picture.
- Data: the mesh as x y normal kind (16 bytes) and z by itself; the textures' steps 4 words apart instead of 3. "x, y + depth": also a vertex' x, y beside its depth and light.

All pictures below have 0 words unlike and the same hits. Base: with list_rows.

| picture | base | LD2 | LD2 + ST2 | + "x, y + depth" | LD2 + ST2, EC = 2 | + "x, y + depth" |
|---|---|---|---|---|---|---|
| 245 | 1,171,262 | 1,132,741 * (-3.3 %) | 1,114,325 (-4.9 %) | 1,105,475 (-5.6 %) | 1,066,365 (-9.0 %) | 1,067,322 (-8.9 %) |
| 160 | 1,325,698 | | 1,260,629 (-4.9 %) | 1,251,543 (-5.6 %) | 1,218,683 (-8.1 %) | 1,214,853 (-8.4 %) |
| 90 | 1,137,753 | 1,089,016 * (-4.3 %) | 1,074,672 (-5.5 %) | 1,058,333 (-7.0 %) | 1,022,551 (-10.1 %) | 1,025,737 (-9.8 %) |

(* with "x, y + depth".) With EC = 2 the layout "x, y + depth" gives nothing more: leave it out. By stage, 245, base -> LD2 + ST2 with EC = 2: vertices 221,692 -> 195,160, setup 423,811 -> 349,010, drawing 464,898 -> 466,508.
Old programs on the new circuit: 245, window, desk, knot and terrain draw the same pictures in the same time (without EC).

Not measured: what the 64 registers give by themselves. The setup with LD2 + ST2 needs 35 integer registers the way pair_ops.py gives them out, and has 29.

Size, yosys, of the added parts alone (pair_size.v; not the circuit, no timing): LD2 about 2,600 LUTs and 512 flip-flops (yosys takes 4 LUTs for each 4:1 choice where 2 and a MUX2 do: then about 1,600); ST2 about 900 LUTs, 128 RAM16SDP4, 640 flip-flops (yosys also counts 2,151 LUT1, which are wires into its wide multiplexers). The wider register numbers (comparators, multiplexers) are not counted.

Models for simulation: the second words go between the core and the cache by name, and ST2's second word is taken from the register file's array by name. Not looked at for timing.

**One bank: the next op's first lanes chosen ahead, through ports (ahead_one_bank.py), at 80 MHz.** For the source with `dm_hv`, `dm_h` (71d75e4 on 138k-fast80). In the core, the op at P's head: the first lane's address goes into a register (`na`), a cycle later the lanes that want another word are known, then the first of them. In the cache: when its stage 1 is empty it takes `na` and waits (`esp`); `hv`, the register that says "Q has this op now", lets it go on and brings the second lane in right behind it (a store: the last lane). If a lane of Q's own op asks again first, what was taken ahead is dropped and taken again later. `q_free` goes into five more registers (as it goes into `hv`), not to an address and not to a RAM.
Ops from the places (put aside before) are not looked at ahead. Nothing by name between core and cache: written for the synthesis, but not synthesized yet. SB_SIM checks that what was taken ahead is the op that came, and found no fault.

Cycles of the stages together; the memory's clock as beside a GPU of 80 MHz (`ck.py 80`):

| picture | one bank | first lane only | and the second | two banks, bound | four banks |
|---|---|---|---|---|---|
| 245 | 1,381,371 | 1,355,288 (-1.9 %) | 1,351,253 (-2.2 %) | 1,281,904 (-7.2 %) | 1,198,538 (-13.2 %) |
| 160 | 1,534,403 | 1,511,350 (-1.5 %) | 1,498,819 (-2.3 %) | | |
| 90 | 1,358,129 | 1,328,682 (-2.2 %) | 1,322,381 (-2.6 %) | 1,247,143 (-8.2 %) | 1,169,590 (-13.9 %) |
| window | 485,659 | 485,087 (-0.1 %) | 483,334 (-0.5 %) | 467,821 (-3.7 %) | 465,007 (-4.3 %) |
| terrain | 264,280 | 262,116 (-0.8 %) | 260,502 (-1.4 %) | 260,887 (-1.3 %) | 252,187 (-4.6 %) |
| knot | 247,046 | | 242,209 (-2.0 %) | | |
| desk | 1,603,709 | | 1,599,346 (-0.3 %) | | |
| random mix of memory ops | 1,478,443 | | 1,468,279 (-0.7 %) | | |

All pictures the same, no errors. At 70 MHz: 245 two banks 1,264,610, four 1,180,675; 90: 1,226,876 and 1,140,934. In ms, 245: one bank 80 MHz 17.3, with the look-ahead 16.9; two banks 80 MHz 16.0; four banks 70 MHz 16.9.

Two banks (two_banks_bound.py): the four-bank cache, held to one word from the even and one from the odd banks a cycle. Not a circuit of two banks: it keeps the four-bank cache's stage more and its choice of one group of four lanes a cycle, which two banks would not need to have.

Size of the added parts (ahead_size.v, yosys): the first lane about 490 LUTs, the second about 350, some 90 flip-flops, without the cache's control.

**Two words a load and a store on one bank (pair_one_bank.py), at 80 MHz.** The cache with one bank keeps four words side by side in its block RAMs, all read at the same row. The second word is the neighbour's: no second bank, no second address, no second tag. So LD2 and ST2 do not need the four-bank cache. One lane's pair a cycle.

Cycles against one bank as it is (245 1,381,371, 160 1,534,403, 90 1,358,129):

| | 245 | 160 | 90 |
|---|---|---|---|
| LD2 only | 1,308,644 (-5.3 %) | 1,454,202 (-5.2 %) | 1,280,593 (-5.7 %) |
| ST2 only | 1,321,523 (-4.3 %) | | 1,290,200 (-5.0 %) |
| both | 1,246,728 (-9.7 %) | 1,391,096 (-9.3 %) | 1,218,267 (-10.3 %) |
| both, lanes chosen ahead | 1,217,228 (-11.9 %) | 1,363,653 (-11.1 %) | 1,182,138 (-13.0 %) |
| LD2 only, **32 registers** | 1,305,925 (-5.5 %) | | 1,278,997 (-5.8 %) |
| both, **32 registers**, "x, y + depth" | 1,222,876 (-11.5 %) | 1,376,235 (-10.3 %) | 1,188,577 (-12.5 %) |
| that, lanes chosen ahead | **1,204,472 (-12.8 %)** | **1,351,477 (-11.9 %)** | **1,169,118 (-13.9 %)** |
| for comparison: four banks at the same clock | 1,198,538 (-13.2 %) | | 1,169,590 (-13.9 %) |

Pictures the same but for the known pixel (423,126) in three runs of 245; no errors. Programs without the new instructions: as with the look-ahead alone (245, window, terrain, knot, random mix).

**64 registers are not needed for this.** pair_setup.py with `32` puts the constants 0, 8 and 16368 into F registers (fregs32.py, MIN16/MAX16 with an F operand) and the setup fits into 29 integer and 28 F registers.

Size, yosys, the added parts alone (pair_one_bank_size.v): LD2 640 LUTs, 512 flip-flops; ST2 about 450 LUTs, 128 RAM16SDP4, 544 flip-flops, and a READ cycle more a store. Control not counted, nothing synthesized.

**Registers of 64 bits, two operations of a thread at once (SIMD): bounds.** The second instruction of a pair costs no issue cycle; its register reads and writes are taken as free. Four banks, 66.7 MHz; pictures the same.

| | 245 | 90 | window |
|---|---|---|---|
| the same operation, aligned registers, no moves (what SIMD would be) | -3.1 % | -2.1 % | -5.6 % |
| any two independent instructions | -5.2 % | -4.9 % | -16.6 % |
| SIMD on top of LD2, ST2 and the look-ahead | -5.2 % | -4.2 % | |

The register file's free half does not help: the ports are the limit, so 2 more block RAMs a lane (32). A second FP unit is about 10,200 LUTs for 16 lanes (synthesis report), a second integer unit 5,700 without shifts (yosys), 8,000 to 10,000 with them (a guess): 14,000 to 20,000 LUTs in all. Not worth it now: the two-word loads and stores give more for about 1,100.

**LD2, ST2 and F registers of 32 bits in a form for synthesis (pairs/*.diff, on 138k-fast80 e7f725e; simulated, not synthesized).** Three diffs, one parameter each (`P2L`, `P2S`, `FALL`), rules in the first one's docs/pair-memory-ops.md. The core and the cache talk through ports: 32 wires for the second word of a load, 32 for that of a store, 16 for the lane stored next, 1 for the kind. Cycles at 80 MHz against the same source with the three at 0 (look-ahead in both):

| | 245 | 160 | 90 |
|---|---|---|---|
| e7f725e | 1,351,253 | 1,498,819 | 1,322,381 |
| LD2 (`P2L`, `FALL`), 32 registers | 1,270,692 (-6.0 %) | | 1,246,843 (-5.7 %) |
| all three, 32 registers, "x, y + depth" | **1,200,784 (-11.1 %)** | **1,350,850 (-9.9 %)** | **1,164,232 (-12.0 %)** |

Pictures the same but for the known pixel in 245. Old programs (245, 160, 90, window, terrain, knot, random mix): the same number of cycles and the same pictures, with the parameters at 0 and at 1. Random tests, 0 wrong: pair_random.py (24 seeds of about 91,000 results with both, 6 with LD2 alone, 4 with ST2 alone: same 8 bytes close together, during misses, some lanes only, LDR / STR between, second-word addresses), pair_random_onchip.py (9 seeds, shared and vertex memory), and the older tests of memory, FMULI / FCVT, 565 instructions. With `FALL` the test of FSAT finds other low 6 bits, as meant.

**Fewer units, shared by the 16 lanes (shared_units.py, plusargs `+K_PX=4` ...: cycles a unit is taken by one instruction).** A timing model in simulation: results are still made at once, a warp may use them later. Sizes: a synthesis report of the one-bank circuit for what is there, yosys models for what sharing would save (choosers included). Nothing synthesized.

| unit | now | shared | MMD 245 / 90 | window | other scenes | saves |
|---|---|---|---|---|---|---|
| pixel unit | 16 | 4 | -0.1 / -0.1 % | 0 | up to +1.2 % (pixel tests) | 1,700-2,000 LUT, 48 DSP |
| float to int | 16 | 8 | +0.4 / +0.3 % | 0 | up to +1.6 % | 650 LUT |
| **both of these** | | 4, 8 | +0.5 / +0.3 % | 0 | -0.5 to +1.6 % | about 2,400 LUT, 48 DSP |
| float to int | 16 | 4 | +0.7 / 0.0 % | 0 | knot +22 %, terrain +18 % | 1,000 LUT |
| reciprocal | 4 | 1 | -0.2 / -0.3 % | 0 | knot +1.1 % | 170 LUT, 6 DSP |
| int multiply and shift | 16 | 8 | +0.4 / -0.1 % | +1.3 % | small | 460 LUT, 20 DSP |
| all integer | 16 | 8 | +2.0 / +1.2 % | +19.8 % | | 1,100 LUT at most |
| all FP | 16 | 8 | +1.0 / +1.3 % | 0 | knot +24 %, terrain +20 % | 4,450 LUT |

Together with LD2, ST2 and the new programs (less waiting for memory, so the units count more): pixel 4 and float to int 8 +0.2 / +0.3 % (160: +0.2 %), all FP at 8 +3.1 / +3.5 %, all integer at 8 +3.0 % (245), one reciprocal unit +0.4 % (245). Differences below 0.5 % are within what a small shift in timing does to the order of the warps.

One FRCP serves 16 vertices, and there is one a vertex, 1.8 a triangle, none a pixel in these programs: even a single unit for all lanes would be busy about 5 % of the time.

**The pixel unit under real overlays.** The desktop's own 2D program with LERP8, PK565 and UP565 (one picture each, 80 MHz, against a painter on the CPU: every pixel of the picture right; the MMD frames above already use MOD565 / HADD565). Cycles with 16, 8 and 4 units:

| | 16 | 8 | 4 |
|---|---|---|---|
| a window moves, one bank | 419,952 | 419,520 (-0.1 %) | 422,256 (+0.5 %) |
| the same, every rectangle half transparent (alpha 200), one bank | 964,416 | 963,696 (-0.1 %) | 973,776 (+1.0 %) |
| a window moves, four banks | 358,176 | 357,888 (-0.1 %) | 358,896 (+0.2 %) |
| half transparent, four banks | 948,864 | 949,728 (+0.1 %) | 959,088 (+1.1 %) |
| a browser's page in a window, one bank | 586,848 | | 587,136 (0.0 %) |
| random overlays, two seeds, one bank | 387,744 | 388,320 (+0.1 %) | 388,896 (+0.3 %) |

So 4 units cost about 1 % at the worst, 8 nothing that can be seen.

**A data cache of two banks in a form for synthesis (two-banks/two-banks.diff, on 138k-fast80 fc67c59; `BK` = 2; simulated, not synthesized).** Each bank is 8 bytes wide, so a pair of LD2 / ST2 lies in one. The stages are those of one bank, with two choosers and two hits; one miss machine for both. Bank = word bit 1 ^ word bit 5. Cycles at 80 MHz, LD2, ST2 and FALL on:

| | one bank | two banks |
|---|---|---|
| 245, new programs | 1,200,784 | 1,118,826 (-6.8 %) |
| 160, new programs | 1,350,850 | 1,273,231 (-5.7 %) |
| 90, new programs | 1,164,232 | 1,085,420 (-6.8 %) |
| 245, old programs | 1,351,253 | 1,226,448 (-9.2 %) |
| window | 483,334 | 468,446 (-3.1 %) |
| terrain | 260,502 | 244,029 (-6.3 %) |
| knot | 242,209 | 233,966 (-3.4 %) |
| random mix | 1,468,279 | 1,399,039 (-4.7 %) |

Without the XOR the gain is about half (-3.1 / -3.3 % in 245 / 90). Pictures the same but for the known pixel in 245; random tests 0 wrong; with `BK` = 1 the cycles of fc67c59. Size by yosys: the cache 4,924 -> 7,645 LUTs, 805 -> 1,101 flip-flops, 20 -> 23 block RAMs, the core about 860 LUTs more, wires between them about 1,630 -> 1,726.

**The base.** The bank has to follow from the whole address, but it is chosen before the base is added. `BA` = 1 (default): sixteen bits made from the bases' low bits when they are written put it right; any base will do, about 140 LUTs more, two or three LUTs more before the choosers. `BA` = 0: without them; then the bases that cached addresses use must be multiples of 256 bytes, and if one was not, bit 24 of 0xF800061C says so until the reset (data are wrong then). The same cycles with both. pair_random.py with bases 8 words apart: `BA` = 1 0 wrong in 4 seeds, `BA` = 0 about 15,000 of 91,000 wrong and the bit set.

**Pixel units and converters shared by lanes, in a form for synthesis (shared-units/shared-units.diff, on fc67c59; after-two-banks.diff: the same on top of two-banks.diff; simulated, not synthesized).** `PXG` (1, 2, 4): lanes that share a pixel unit, `CVG` (1, 2): lanes that share a converter to integers. The lanes of a unit lie side by side (0..3, 4..7, ..). A shared pixel unit gives its results PXG - 1 cycles later, and no FP instruction issues in those cycles after it (the way FRCP does it already); a shared converter a cycle later, and the next conversion, or FP instruction of the same warp, waits one cycle. So results still come in the order of issue, which the scoreboard counts on. Cycles at 80 MHz, LD2, ST2, FALL on:

| | 1, 1 | PXG 4 | PXG 4, CVG 2 | with two banks: PXG 4 | PXG 4, CVG 2 |
|---|---|---|---|---|---|
| 245, new programs | 1,200,784 | +0.1 % | +0.2 % | 1,120,072 | 1,124,370 |
| 160 | 1,350,850 | 0.0 % | 0.0 % | 1,274,100 | 1,276,890 |
| 90 | 1,164,232 | +0.1 % | +0.4 % | 1,083,760 | 1,089,583 |
| 245, old programs | 1,351,253 | +0.1 % | +0.6 % | 1,226,674 | 1,227,861 |
| window | 483,334 | 0 | 0 | 468,446 | 468,446 |
| terrain / knot / mix | | 0 | +0.7 / +1.7 / +0.1 % | | |

Real overlays (tg_2d), PXG 4 and CVG 2: a window +0.4 %, half transparent +1.2 %, a page 0.0 %. Size of these parts alone, yosys, LUTs and carries / flip-flops / DSPs of the pixel units: 6,877 / 3,024 / 64; PXG 4: 4,794 / 2,212 / 16; PXG 4, CVG 2: 3,644 / 2,260 / 16; PXG 2, CVG 2: 4,365 / 2,534 / 32. (Gowin's synthesis makes less of all of them.) A LUT more stands before a shared converter.

units_random.py makes programs in which FP, conversions, pixel instructions and integers lie close together, partly in some lanes only; the results are compared with those of the circuit that shares nothing: 16 seeds of 42,924 words, 0 unlike (8 of them with two banks too). Two faults put in on purpose (a rule for waiting left out) were found.

## One multiplier for integers and FP (studied, not worth it now)

`mulshare.py` puts a timing model into a copy of `core_pipe_wide.sv` (simulation only: the results are still made and written at once; the multiplier, the integer write port and the waiting warp are modelled). A lane has one MULT27X36 and one MULT12X12 for integer multiplies and all shifts, and one MULTALU27X18 for FMUL, which is in it a cycle later.

- A1 (`+MS=1`): FP on the integer multiplier; an integer multiply or shift may not follow right behind an FMUL.
- A2 (`+MS=1 +MOFF=1`): the same with registers in front of it; no conflict, the integer result comes a cycle later.
- B (`+MS=1 +MOFF=1 +KS=2 +KL=3 +KH=4`): integers on the FP multiplier: shifts in 2 passes, MUL 3, MULHU 4.

Cycles at 80 MHz on fc67c59 with P2L = P2S = FALL = 1, against the same circuit unshared (changes up to about 0.4 % either way are the order of the warps):

| | frame 245 | 160 | 90 | window | terrain | mix | knot |
|---|---|---|---|---|---|---|---|
| A1 | +0.3 % | +0.2 % | +0.7 % | 0 | -0.1 % | +0.1 % | +1.4 % |
| A2 | +0.2 % | +0.1 % | 0.0 % | +2.4 % | -0.4 % | +0.3 % | +0.1 % |
| B | +0.1 % | +0.1 % | +0.1 % | +3.4 % | +3.0 % | +0.6 % | +2.2 % |

Size of what stands round the multipliers, a lane, yosys (`mulshare/lane_size.sv`; LUT without LUT1 + ALU / FF): as now 194 / 150, A1 244 / 150, A2 243 / 137 (and the DSP's own input registers), B 224 / 248. So 16 lanes need about 800 (A) or 480 (B) LUTs MORE; 16 (A) or 40 (B) of 298 DSP places come free, of which about 162 are in use. The integer multiplier's path is at about 0 ns of slack at 80 MHz in routed circuits, so A1's multiplexer in front of it does not fit there. Not written as a circuit, not synthesized.

**LD2 and ST2 by the compilers.** tools/shc: `TG_PAIRS` = 1 (LD2), 2 (ST2), 3 (both), default 0: then every program is the same as before, word by word. Two loads or stores of the two words of one 8 bytes are put side by side where nothing between them is in the way, get neighbouring registers (either order: the word at the address goes with the even register) and become one instruction; order.py keeps them together. The base has to be known as a multiple of 8 bytes, from sums, shifts and products; an address that comes out of memory can be given as `x & ~3`. And it has to be known as one of the SDRAM on every way to it (`sdram()`, bit 22; a launch's addresses are taken to be multiples of 8 bytes in the SDRAM): in the shared and the vertex memory there is no second word. So toon_setup and first_setup get no pairs: their records go to the one or the other. Only for circuits with `P2L`, `P2S` (and `FALL`). sim32.py stops at an odd register, another base or an address in the chip's own memories.

| program | instructions | with pairs | LD2 / ST2 |
|---|---:|---:|---:|
| knot_vs | 69 | 65 | 1 / 3 |
| knot_setup | 246 | 238 | 7 / 1 |
| terrain_setup | 234 | 224 | 11 / 0 |
| toon_vs_dance | 181 | 171 | 10 / 0 |
| toon_light_vs_dance | 115 | 105 | 10 / 0 |

Tests (without a circuit): the old ones with the switch at 0 and at 3, and test_pairs.py, random programs whose two addresses are the same memory in some threads and not in others: 160 programs, 1,429 LD2, 1,420 ST2, 0 wrong. `wide` of test.py does not run on this branch (sim/sched.py lacks `cost`), with and without this change.

**Those programs on the simulated circuit.** tools/shc/test_system.py runs compiled programs on the whole 138K circuit with its caches (tb.v; core of 138k-fast80 at 7e942cb, which reports pairs in the chip's own memories; one bank, `PXG` = 4, 80 MHz timing) and compares every word of the first 8 MB with sim32.py. 48 jobs (3 seeds, switch at 0 and at 3) and 24 more of random programs (12 seeds, 16 programs each): 0 words differ, no pair in the shared or the vertex memory. Cycles of the launches with pairs, against the same without:

| launches | with pairs |
|---|---:|
| knot_vs, knot_setup | -13.0 % |
| terrain_vs, terrain_setup | -11.2 to -21.8 % |
| waves_vs | -2.1 % |
| model_vs, model_setup | -9.7 to -12.6 % |
| dragon_vs, model_setup | -3.6 to -6.6 % |
| toon_vs_dance, 240 vertices | -16.8 to -18.8 % |
| toon_light_vs_dance, 240 vertices | -21.3 to -23.5 % |
| random programs of test_pairs.py | -9.0 to -13.7 % |

The data are random and no pixels are drawn: these are not times of a picture. Two things of toon.cpp had to be changed for this circuit (the test does it): its vertex memory keeps 16 bits at a place, toon.cpp stores 32, so the vertices go to the SDRAM; and a slot of the shared memory is given back by a store to half word 25, not by the 32-bit one to 24. Without the second the launch never ends, with and without pairs. A pair at 8 n + 4 is no mistake here: the compiler makes it when the even register belongs to the second word.

**The same in the Mesa driver, and wait fields.** (The driver is not on this branch.) Its programs had wait fields of 0, "wait for everything". With sbann.py's rule in the driver, and then LD2 and ST2, on the simulated circuit (one bank, `PXG` = 4, 80 MHz timing), cycles of all launches of a picture, every word of the memory compared with the driver's model, 0 wrong:

| picture | before | wait fields | LD2, ST2 alone | both |
|---|---:|---:|---:|---:|
| one triangle | 298,080 | -4.0 % | 0.0 % | -4.0 % |
| a textured surface | 1,377,792 | -14.8 % | 0.0 % | -14.8 % |
| two passes | 2,934,720 | -7.6 % | 0.0 % | -7.7 % |
| instances, blended | 1,726,176 | -2.4 % | -0.2 % | -2.6 % |
| large pixel shaders | 7,355,952 | -5.3 % | -2.5 % | -7.5 % |

The desktop's 2D program, wait fields only: window -1.8 %, glass -2.4 %, page -2.0 %, random rectangles -2.0 to -2.1 %.

**A mistake found by that comparison:** circuits with `LEAN` = 1 (`DSP1`; all for the board) have no MULHU, but the driver used it for whole numbers divided by a number (`n % 5` gave 5, not 0). Products of 16-bit halves instead: 0 wrong.

## Four words a load or store, pixels put together, other shapes, RGBA (2027-01-01, simulated only)

Source: 138k-fast80 as of a3eb00f and later, one bank, 16 lanes, memory as at 80 MHz. Cycles of three frames of the figure; 160's base runs the LD2 / ST2 programs too.

| | 245 | 90 | 160 |
|---|---|---|---|
| now (LD2, ST2) | 1,248,528 | 1,213,392 | 1,403,616 |
| program only: the setup's record stored by more ST2 | -2.3 % | -2.8 % | -2.3 % |
| LD4, ST4 (`four-words/quad_core.py`) | -7.8 % | -8.8 % | -7.2 % |
| and pixels put together (`pixel-merging/qmerge.py` 4, `qmirror.py`) | -14.6 % | -13.1 % | -15.9 % |

Pictures: 90 and 160 the same; 245 differs in one pixel, known from before (two triangles at the same depth). A moved window -1.3 %, a terrain -1.1 % (from the pixels only; their programs are as they were).

**LD4 / ST4.** LD4 is LD with ins[17:16], ST4 is ST with ins[27:26]; register and address (16 bytes) are multiples of four. A row of the data cache already holds four words, so its memories and its port to DDR3 stay as they are. The registers take four cycles instead of one; an ST4 waits in the LSU until its last word has come.
Bits 25 and 4 of an ST4 say which words are left alone: 1: word 3; 2: word 2; 3: words 0 and 3 (the program text of `quad_scene.py` has them in the address' two low bits and moves them). The address has to be a multiple of 16 bytes. The setup's record needs this: its words 3, 6, 20 and 23 are put there once, before all frames, and must not be written. LD4 in the vertices alone: -1.3 %; most of the gain is the setup, 29 -> 12 store lines.
Bits 25 and 26 are the sixth bits of registers in a core with 64 of them: with those other bits are needed. Not tried: LD4 / ST4 from the compiler.

Size, from Gowin's synthesis with the settings of f82 (PXG=4, one bank), and LUT levels counted in its netlist (`netlist_levels.py`; not placed or routed, so its clock is unknown):

| | f82 | first form | now |
|---|---|---|---|
| LUT | 68,042 | +2,332 | +1,909 |
| FF | 45,365 | +1,177 | +1,183 |
| LUT-RAM | 1,363 | +256 | +257 |
| groups of registers behind the choice of the next warp that got a level deeper | | 73 of 79 | 1 of 76 |

Block RAMs as before, no new pipeline stage. The first form stopped the choice of the next warp by a comparison (a level in the longest paths) and picked a load's words by a chooser before the registers; now the stop comes from a register and the words move down. Most of what is left: +736 LUT to gather three more words of 16 lanes for the cache, +1,026 to hold and move a load's words. A level or two deeper still: the marks of stored words (3 -> 5), the read register's number (8 -> 9), the unit's pair flag (8 -> 9).

`p4.diff` is the same behind a parameter of `top_ddr.sv`, `P4` (one bank only; for the source of the branch 138k-fast80 at acc2dc3; `git apply`). Bit 25 of 0xF800061C says that the circuit has it. Synthesized on the source of aeae877, not placed, not on the board; on acc2dc3 itself only the patch was tried, nothing was run:

| | LUT | FF | SSRAM | BSRAM |
|---|---|---|---|---|
| before | 68,069 | 45,405 | 1,363 | 258 |
| `P4` = 0 | 68,069 | 45,405 | 1,363 | 258 |
| `P4` = 1 | 69,982 | 46,584 | 1,621 | 258 |

With `P4` = 0 the netlist is the one from before: `same_netlist.py A.vg B.vg band_host_system` finds 113,773 parts on both sides and none that is joined otherwise (encrypted parts and what is outside of that module are not compared). Simulated with `P4` = 1: `quad_random.py` 4 seeds, 288,120 results, 0 wrong; MMD in as many cycles and with the same pictures as `quad_core.py`.

`quad_random.py`, random LD4 / ST4 among LD2, ST2, LD, ST, LDR, STR, in branches and during misses: one bank 8 seeds, 577,440 results, two banks 4 seeds, 288,120 results, 0 wrong. A circuit that does not know bits 25 and 4 gets 6,656 of 72,840 wrong. The tests of LD2 / ST2: 0 wrong.

With two banks (`two_banks_port.py`, then the same `quad_core.py`), against one bank with LD2 / ST2:

| | 245 | 90 | 160 |
|---|---|---|---|
| two banks | -6.0 % | -6.7 % | -5.9 % |
| one bank, LD4 / ST4 | -7.8 % | -8.8 % | -7.2 % |
| two banks, LD4 / ST4 | -10.7 % | -11.8 % | -9.9 % |

**Pixels put together.** Behind the early depth test a quad has only 2.3 to 2.7 pixels. Quads of one triangle that leave each other room share four lanes; every pixel then needs its own x, y. Anti-aliasing works on the finished picture at scan-out, so this does not reach it.
**It breaks programs that look at their neighbours** (`fwidth`, `dFdx`, `dFdy`): a neighbouring lane may now hold a pixel of elsewhere. A desktop of several passes a tile, whose picture colours pixels by `fwidth`, came out with 31 to 42 other pixels; with that one instruction taken out of its program it was the same everywhere, passes and blending included. So the circuit needs a bit per program that turns this off, set by the compiler. Smaller warps alone (`fewer_quads.py`) change nothing. As written for simulation it is far too large: synthesis on f82 (4 back, not mirrored; `for_size.py`) gives +17,235 LUT, +3,876 FF, +6 block RAMs, about 15,500 of the LUTs and some 40 levels in the queue that looks for room and moves its entries; what follows it (each pixel's own place, conversion, ROP) is about 2,000. A queue that keeps a pixel's place in the tile (10 bits) instead of 54 bits and works in stages might come to 2,500-3,500 LUT in all: a guess, not measured. The mirrored form crashed the synthesis. Six more scenes (textures, knots, waves, random triangles) were the same.

**The same for synthesis, two quads at most** (`pixel-merging/qmg.diff`, parameter `QMG`, for the source of 138k-fast80 at 277e7eb, applies to ded35d1 too; `git apply`; how it is made: docs/pixel-merging.md in it). One quad waits, a quad takes one other, turned over in one of four ways. Offline (`packing.py`) this keeps 24 / 22 / 18 % of the lane groups away (245 / 160 / 90), against 31 / 28 / 23 % of the large form above, which cost +17,235 LUT.

| with LD4 / ST4 | 245 | 90 | 160 | window | knot | waves | terrain |
|---|---|---|---|---|---|---|---|
| `QMG` = 0 | 1,151,040 | 1,106,976 | 1,303,248 | 526,512 | 252,240 | 263,760 | 272,688 |
| `QMG` = 3 | 1,086,816 | 1,063,776 | 1,210,800 | 521,328 | 245,328 | 258,144 | 270,960 |
| | -5.6 % | -3.9 % | -7.1 % | -1.0 % | -2.7 % | -2.1 % | -0.6 % |

With LD2 / ST2 only, 245: -4.9 %. The added cycles (one each for the second quads' x and y, one for each second quad in the colour buffer) are in it.

| Gowin, settings of f83 | LUT | FF | SSRAM | deepest path |
|---|---|---|---|---|
| `P4` = 1, `QMG` = 0 | 69,982 | 46,584 | 1,621 | 14 levels |
| `P4` = 1, `QMG` = 3 | 71,646 | 47,409 | 1,654 | 14 levels (12 in the rasterizer) |

With both 0 the netlist is the one from before (113,773 parts, none joined otherwise). Not placed, not on the board; the synthesized netlist itself was not simulated.
Pictures: 11 scenes the same (figure, window, desktop, knot, waves, terrain, random triangles), with `QMG` = 1 and 6 too; 10 of them were run again after the last change (the count of waiting quads in a register), in the same number of cycles. In one more, 245 with the LD2 / ST2 programs, a pixel differs where two triangles lie at the same depth; it changes with the timing of the circuits without this too. Passes that look at their neighbours need CTRL bit 6 (word 8 of the pass, 0x40): the desktop has 29 other pixels without it and none with it. `stopbit.py` puts it into a scene, in every pass or every other one.

**Other shapes** (`pixel-merging/emit.py`, offline, lanes used against 2x2, frames 245 / 90 / 160, window): 1x2 across -23 / -20 / -22 %, -1 %; 1 pixel -44 / -34 / -40 %, -2 %; 4x2 +55 / +38 / +46 %, +2 %; 4x4 more than twice. 1x2 needs 8 sets of constants a warp instead of 4, 1 pixel 16; putting quads together (-31 / -23 / -29 % offline, mirrored) keeps 4.

**An integer and an FP instruction side by side** (`dual_count.py`, `dual_print.py`). A warp of the other kind was ready in 29 % of the cycles in vertices and setup, 52 to 68 % in drawing, 44 % in the window. But in drawing FP instructions are only 24 to 25 % of the cycles and the rest 55 to 59 %, so at most about a quarter of the drawing goes, and in the window (3 % FP, 95 % others) nothing. Vertices and setup wait for the LSU.

**RGBA 8888 in the tiles** (`blend_wide.sv`, estimated). Colour memories 8 -> 16 block RAMs. Blending a bank, LUT + ALU by yosys without DSP: 521 now, 793 for RGB 888, 1054 for RGBA with today's 5-bit weight, 1605 with an 8-bit one; four banks. A 640x480 picture written out: 614 -> 1229 KB.

## Where a frame's time goes with LD4 / ST4 and `QMG` (2027-01-02, simulated, memory as at 80 MHz)

`frame_table.py RUN..` reads the recorder's file. Shares of the frame in cycles, frame 245 (1,086,816 cycles) and a moved window (521,328):

| | vertices, skinning (3 programs) | triangle setup | drawing | nothing runs |
|---|---|---|---|---|
| share of the frame, 245 | 24.6 % | 32.4 % | 38.2 % | 4.0 % |
| an instruction goes | 26 to 79 % | 69.7 % | 59.0 % | |
| none goes, most warps wait for memory | 17 to 71 % | 27.2 % | 0 | |
| ... for a texture / for FP | 0 / 1 | 0 / 1 | 9.6 / 8.2 % | |
| no warp is there | 0 | 0 | 17.3 % | |
| the load / store unit is taken | 83 to 96 % | 92.2 % | | |
| the data cache answers | 33 to 49 % | 40.8 % | | |
| window | | | 92 % (83.5 % of it an instruction goes, 10 % memory) | 8 % |

What happens when one thing gets better (frames 245 / 90 / window):

| | 245 | 90 | window |
|---|---|---|---|
| memory clock twice as fast | -4.1 % | -4.9 % | -2.5 % |
| four times, short delay | -6.0 % | -6.6 % | -4.2 % |
| 16 warps | -1.6 % | -1.4 % | -4.8 % |
| a pixel unit for every lane (`PXG` = 1) | -0.2 % | -0.1 % | 0 |
| walker twice as wide (`WQ` = 8) | -0.1 % | -0.1 % | -1.2 % |
| pixel queue 4 longer | -0.3 % | -0.1 % | -0.5 % |
| lanes chosen ahead, all (`AHD` = 2) | -0.3 % | -0.5 % | |
| **8 misses at once (`NB` = 8)** | -2.1 % | -2.2 % | -0.7 % |
| 4 places for ops put aside (`NS` = 4) alone | +0.1 % | +0.1 % | -0.1 % |
| **both** | -2.7 % | -3.0 % | -0.9 % |
| **a vote and its branch in one instruction** (`vote-branch/`) | -1.3 % | -0.9 % | not used |
| **all three** | -3.8 % | -3.9 % | -0.9 % |

Frame 160: 8 misses -1.6 %, both -2.0 %, the branch -1.7 %, all three -3.6 %. Pictures the same in all of the bold rows (figure 3 frames, window; 8 misses in a knot, waves, a terrain too), `quad_random.py` 4 seeds with 8 misses, 288,120 results each, 0 wrong. Not everything gains: the knot's and the terrain's vertices take longer with 8 misses (whole scene +1.3 % / +0.8 %, with 4 places +2.5 % / +1.8 %), the same knot in launches of 24 gains 0.3 %.

Gowin, `P4` = 1, `QMG` = 3: `NB` 4 -> 8: LUT 71,646 -> 71,818, FF +85; with `NS` = 4: 71,856, FF +143; deepest path 14 levels in all three, the clear of eight enables (`nbuf_valid`) 11 -> 12.

**The load / store unit in the setup** (`lsu_wait_one_bank.py`): 12 cycles of answers a load and 10 a store, but 9 and 6 before the first answer and 3 and 7 between answers. Constants into registers (LDK, MOV.F) are 7.8 % of the instructions of a figure and 18 % of a window's.

**VOTE and BRALL in one** (`brv.diff`, parameter `BRV`, for 138k-fast80 with `QMG`): the figure's pixel program asks five times whether all lanes agree, a compare and a branch each time: 21 % of the instructions while drawing. `BRV rs, L` (BR with nzp = 0 and ins[24], rs at [22:18]): goes to L if bit 15 of rs is set in every lane that runs. `fuse.py` changes a scene's program, 62 -> 57 instructions. A circuit without it never takes that branch: a picture comes out, but wrong or slow; software has to ask first: bit 27 of 0xF800061C says that the circuit has it.

Gowin, with `NB` = 8, `NS` = 4: `BRV` 0 -> 1: LUT 71,856 -> 71,860, FF and the rest the same, no group of registers deeper; with 0 the netlist is the one from before (120,284 parts). The status bit 27 came after these runs and was not synthesized. Random triangles, a desktop, knot and a mixed picture with `BRV` = 1 and `NB` = 8: the same pictures. The random test came later, see the end.

## Mesa on the circuit, `QMG` off and on; programs of more than 512 instructions (2027-01-02, simulated)

Source: 138k-fast80 c92a559, `P4` = 1, CTRL bit 6 never set. Jobs as Mesa hands them to the GPU: `tri.c` scenes 0 to 7 and 9 to 11, and 26 programs of GTK 4 (shadows, round borders, gradients; 14 of them with `fwidth`); `one_job.sh` runs one and compares the whole memory afterwards.

* **`QMG` = 3 changes nothing in any of 118 jobs**: the 256 MB are the same bit for bit, and the same as the C++ model's but for the sign of NaNs in 8 jobs, which is so with `QMG` = 0 too. Mesa works `fwidth` out from the triangle's planes and looks at no neighbour, so its passes do not need bit 6. Time of all jobs together -0.9 %; most -0.3 to -1 %, the best -3.3 %, the worst job +0.1 %.
* A program of ours that does look at its neighbours (the desktop demo) has 29 other pixels without bit 6, as before: the comparison would show it.
* Left out: scene 8 (4096 x 4096, too much to keep), and ten GTK programs that the driver does not give to the GPU (too long, or too few registers).

**A fault of the circuit came out of it, with `QMG` = 0 too: a program of more than 512 instructions goes wrong.** An instruction cache refill made its SDRAM address as `{pbase[MA-9:2], pf_line[5:0], 4'b0000}` when instructions have 64 bits, and bit 9 of the instruction's number (`pf_line[6]`) was lost: from instruction 512 on the program's beginning comes again. The GTK jobs with such programs (the longest: 926 instructions) never ended. It is there since the 138K's first circuit with 64-bit instructions (be374f3). Figure and window programs are shorter. The model runs them rightly, so tests on the model do not see it.

`long-programs/pc9.diff`: the bit is added to the base in the cycle that takes the line. An OR is not enough, a program may begin at any multiple of 4 KB (`TINYGPU_BO_PROGRAM`): with a program moved by 4 KB the OR hangs, the sum is right. Synthesis (`P4` = 1, `QMG` = 3): LUT the same, +16 FF, +16 ALU, no register group deeper. Not placed, not on the board.

## BRV at random and in the compiler; why 8 misses can be slower (2027-01-02, simulated, 138k-fast80 51ac621)

**`vote-branch/brv_random.py`**: 24 programs a seed of up to about 800 instructions, launches of 113 to 127 threads (the last warp has lanes without a thread). `BRV` forwards, several in a row, backwards as a loop, and between a CMP and the branch that belongs to it; with all lanes or only some between BNZ / BZ and JOIN, where those that wait have bit 15 set or not; rs loaded, or written 0 to 3 instructions before. 6 seeds, 662,431 results, 0 wrong; the same with CMP and BRp in its place, 643,824 results, 0 wrong. Two circuits broken on purpose (no wait for rs; lanes that wait have a vote) give 80 to 91 % wrong results.

**tools/shc**: `TG_BRV=1` writes `BRV` for a vote and its branch; default off, then every program is as before. `KINDS=vote test_system.py`: random C++ programs with `all_negative` on the simulated circuit, 4 lists of 16: memory as sim32.py says, with and without, and the same results in both. Up to 15 instructions fewer a program; the time of these programs, which mostly wait for memory, does not change (-0.2 to +0.3 %).

**NB = 8 and the vertices of the knot and the terrain** (`cache_requests.py`, `cache_requests_read.py`). It is not the order of the DDR3's work: reads that change to another 4 KB are 6 -> 12 and 36 -> 21. It is that lines push each other out of their one place: lines read again within the next 8 reads, 41 -> 180 (knot), 160 -> 329 (terrain): a line that a warp still needs goes, because another warp stores to the same place. It is chance and not a property of 8 misses: with the same launches in groups of 24, and with the terrain's triangle table 8 or 16 KB further on (the same picture), 8 misses are faster than 4:

| vertices and setup, cycles | 4 misses | 8 misses |
|---|---:|---:|
| knot | 57,264 | 60,576 |
| knot, groups of 24 | 64,896 | 62,160 |
| terrain | 85,200 | 87,360 |
| terrain, groups of 24 | 91,536 | 82,896 |
| terrain, table moved by 8 KB / 16 KB | 86,496 / 88,512 | 85,056 / 86,640 |

Mixing bits of the tag into the place (three ways) is no cure: figure -0.5 to -0.9 % with 8 misses and the best of them, but knot +1.4 % with the same one, window +0.8 %, and it would be a level more in front of the tags.

## Where a frame's time goes with ST4, BRV, 8 misses and `QMG`; the programs again (2027-01-02, simulated, memory as at 80 MHz)

Source: 138k-fast80 51ac621 with `BRV` and the forms of `P4`; `P4` = 2, `BRV` = 1, `NB` = 8, `NS` = 2, `QMG` = 3. Programs with LD2 / ST2 / ST4 and `BRV`. The pictures of all rows here are the same pixel for pixel unless it says so.

| | frame 245 | frame 90 | frame 160 | window |
|---|---:|---:|---:|---:|
| start | 1,076,880 | 1,056,000 | 1,196,256 | 517,440 |
| pixel program in another order (`draw-supply/mmd_ps_depth_early.s`) | 1,070,112 | 1,048,656 | 1,187,472 | |
| and a shorter setup (`draw-supply/setup_shorter.py`, 416 -> 393 instructions) | 1,067,952 | 1,047,216 | 1,182,288 | |

The pixel program's other order without `BRV` (the same simulator): 1,088,832 -> 1,085,376 (-0.3 %), 1,066,944 -> 1,058,016 (-0.8 %), 1,218,144 -> 1,208,352 (-0.8 %).

Frame 245: drawing 37 % of the time, setup of the triangles 32 %, vertices 19 %, two small launches 6 %, idle 4 %. An instruction goes out in 55 % of the cycles of drawing, 77 % of the vertices', 71 % of the setup's. The load / store unit is taken 92 % of the setup and 86 % of the vertices: that is what they wait for, not the number of instructions, and why 23 instructions less bring 0.1 to 0.4 %.

**The idle 4 % is the bench's, here and in the tables above**: twice 20,536 cycles in which `tb.v` sends about 25 register writes over the slow SPI. On the board a DMA list does that. And the names of the instruction classes that `frame_table.py` printed until now were wrong (LD / LDC, ST, TEX and so on stood at other classes); they are right from here on.

**Cycles of a memory operation** (`lsu_wait_one_bank.py`, `lsu_wait_print.py`, `draw-supply/first_answer.py`; frame 245): vertices, loads 20.2 (answers 6.0, before the first one 7.3), stores 21.1 (answers 16); setup, loads 31.1 (answers 12.2, before the first 8.3), stores 23.0 (answers 9.9, one lane a cycle; before the first 5.6, between 5.4). Without a miss, and with another operation just before it, the first answer comes after 2 cycles for about half of the loads and after 4 for most of the others. Counted that way the start is short; the two scripts do not begin to count at the same place, and the difference to the mean of 7 to 8 cycles above (misses, and what comes before the operation is in the queue) has not been taken apart.

**What did not help or only a little** (`draw-supply/`):

* `wof.py`, the tile's clear beside its write-out, and an empty tile that makes way: -0.4 / -0.6 / -0.1 % (245 / 90 / window). Not synthesized.
* `nqa.py`, how long a quad waits for company: shorter and adaptive forms up to +1.6 %, twice as long -0.1 to -0.2 %; one pixel of equal depth changes in some. Left as it is.

**The desktop's own 2D program with a vote** (`draw-supply/tg2d_votes.py` changes `driver/user/tg_2d.c` and `driver/common/tg_waits.h`): a warp whose pixels all belong to an opaque picture, texel on pixel, takes a short way without JOINs. `TG_FAST=2`: VOTE and BRALL, for today's circuits; `TG_FAST=3`: `BRV`. Cycles, without the DMA's copies:

| | as it is | VOTE, BRALL | `BRV` |
|---|---:|---:|---:|
| a window moves | 416,496 | 406,272 (-2.5 %) | 398,496 (-4.3 %) |
| a browser's page | 569,712 | 527,088 (-7.5 %) | 512,400 (-10.1 %) |
| the window, every rectangle half transparent | 941,520 | 977,808 (+3.9 %) | 955,776 (+1.5 %) |
| random, seeds 3 / 7 / 12 | 436,080 / 455,088 / 281,136 | 394,608 / 424,992 / 248,592 | 384,672 / 410,736 / 243,120 |

Every pixel of the 8 pictures a column is right (random seeds 4 and 9 too), and so are 180 random pictures of the VOTE form on the C++ model; the model has no `BRV`. The test counts 16 pixels in row 1016, below the picture, in every column: the bench puts its own first program there. Where the circuit has the DMA's COPY the driver gives it opaque rectangles from 128 x 128 pixels on, so the board gains less than this; it was not measured there. A first try added two registers in a load's address: there is no such form, one of them is dropped without a word.

**Two banks on this source** (`two-banks/two-banks.diff` merged by hand onto the source above; `NB` = 8, `NS` = 2, `QMG` = 3, `BRV` = 1 in the circuit, programs without `BRV`; the pictures are the same):

| | 245 | 90 | 160 | window |
|---|---:|---:|---:|---:|
| one bank, LD2 / ST2 | 1,136,208 | 1,119,504 | 1,259,040 | 517,440 |
| one bank, and ST4 | 1,088,832 | 1,066,944 | 1,218,144 | 517,440 |
| two banks, LD2 / ST2 | 1,066,656 | 1,049,520 | 1,195,536 | 501,600 |

Two banks bring 5.0 to 6.3 % where there is no ST4, but only 1.6 to 2.0 % more than one bank with ST4 (window 3.1 %), for about +3,600 LUT (yosys, the older source). Two banks together with ST4 are not measured here: the two-bank cache has no stores of four words on this source. With LD4 / ST4 on the older source they brought about 3 % on top (see above).

**What an earlier start of the next memory operation could bring** (`later_start.py`, `op_start.py`; the same circuit, one bank). Not built; the start was made later on purpose, and the slope read backwards:

| the next operation starts later by | 245 | 90 | window |
|---|---:|---:|---:|
| 0 | 1,067,952 | 1,047,216 | 517,440 |
| 1 cycle | 1,078,176 (+1.0 %) | 1,058,448 (+1.1 %) | 518,448 (+0.2 %) |
| 2 | 1,101,072 (+3.1 %) | 1,076,304 (+2.8 %) | 520,464 (+0.6 %) |
| 3 | 1,111,440 (+4.1 %) | 1,098,048 (+4.9 %) | 523,056 (+1.1 %) |

(The pictures are the same but for the known pixel of equal depth, in 245 with 2 cycles.) An operation right behind another and without a miss waits 2.7 cycles for its first answer, in the setup and the vertices 15,113 of the 27,018 times that an operation begins and gets an answer before its misses are back. So about 2.6 to 2.9 % if every start cost nothing, about 1.5 % for those that could overlap. An estimate along a line, not a simulated circuit.

A load of the setup, 31.1 cycles: answers 12.2; before the first answer 8.3, which is more than one start, as 3,823 of 6,986 loads miss, go aside and begin a second time; between answers 2.6; nothing in the unit 3.4; waiting with only misses left 3.5; the register file 0.6; the rest 0.5.

**Lines of the data cache fetched ahead, and where a line lies** (`lines-ahead/`; 2027-01-02, one bank, 8 misses under way, 256 lines of 128 bytes, each with one place only). Simulated, not synthesized:

| | 245 | 90 | 160 | window | terrain | waves |
|---|---:|---:|---:|---:|---:|---:|
| as it is | 1,067,952 | 1,047,216 | 1,182,288 | 517,440 | 273,120 | 256,272 |
| lines read come at once, nothing of the DDR3's time taken (`ideal_lines.py`) | -3.6 % | -3.9 % | | -4.2 % | | |
| the same, 16 cycles later | -2.1 % | -2.4 % | | -2.7 % | | |
| next line too at a miss, 4 of 8 places free (`next_line.py` +PFM=1 +PFF=4) | -0.7 % | -0.3 % | | -1.0 % | -1.3 % | -0.2 % |
| also when such a line is used first, 6 free (+PFM=2 +PFF=6) | -0.7 % | -1.0 % | | -1.3 % | -1.4 % | -0.2 % |
| a line's place: bit 3 ^ bit 8 of its number (`mixed_index.py 3:8`) | -0.8 % | -0.6 % | 0.0 % | -0.3 % | +2.2 % | 0.0 % |
| bit 2 ^ 8, bit 3 ^ 9 | -0.9 % | +0.1 % | -0.4 % | -0.2 % | -1.3 % | +0.2 % |
| all eight bits ^ the next eight | -1.1 % | -1.3 % | -0.6 % | +0.8 % | -0.4 % | 0.0 % |
| two bits, and +PFM=2 +PFF=4 | -0.9 % | -1.0 % | -1.0 % | -2.3 % | -1.7 % | -0.2 % |

Pictures: the same, but for the known pixel of equal depth in 245 in some of the runs. Eight or sixteen wishes kept instead of one (`wishes.py`): no better, more lines for nobody. A third to a half of the lines fetched ahead is never used.

Why lines are read again: the vertices read 4,958 lines, 2,754 of them for a second time, much of it the light's map of depths: its rows are 2,048 bytes apart and 512 long, so it has only 64 of the cache's 256 places. In the setup 1,464 of 4,493 are read again. A line that is read costs about 4 cycles of the frame (38,448 cycles for 9,884), so without any second reading about 1.5 %, and with the arrays moved apart (`place_arrays.py`, counted from the accesses, not simulated: 1,207 fewer misses of 22,334) about 0.4 %. Other orders of the quads or the vertices were not tried; they cannot bring more than that 1.5 %.

**24 lanes with everything of the 16-lane circuit of 2027-01-02** (`lanes-24/`; ST4, BRV, 8 misses under way, quads put together, 4 lanes a pixel unit, one bank, 8 warps). Simulated; not synthesized in this form, no clock is known for it. Milliseconds a picture, against 16 lanes at 80 MHz:

| | 245 | 90 | 160 | window | terrain | waves |
|---|---:|---:|---:|---:|---:|---:|
| 16 lanes, 80 MHz | 13.35 | 13.09 | 14.78 | 6.47 | 3.41 | 3.20 |
| 16 lanes, 70 MHz | 15.05 | 14.68 | 16.67 | 7.35 | 3.82 | 3.59 |
| 24 lanes, kernels in blocks of 16, 80 MHz | 12.59 (-5.7 %) | 12.56 (-4.1 %) | 13.86 (-6.2 %) | 5.21 (-19.5 %) | 3.21 (-6.1 %) | 3.15 (-1.8 %) |
| the same, 70 MHz | 14.13 (+5.8 %) | 14.07 (+7.5 %) | 15.52 (+5.0 %) | 5.90 (-8.8 %) | 3.58 (+4.8 %) | 3.52 (+9.9 %) |
| 24 lanes, kernels in blocks of 24, 80 MHz | 11.72 (-12.2 %) | 11.73 (-10.4 %) | 13.02 (-11.9 %) | no kernel | not tried | not tried |
| the same, 70 MHz | 13.25 (-0.7 %) | 13.18 (+0.7 %) | 14.60 (-1.2 %) | no kernel | not tried | not tried |

As fast as 16 lanes at 80 MHz (a line through the two clocks): blocks of 16 at 74 to 76 MHz in MMD, blocks of 24 at 69 to 70.5, the window at 63.

- Pictures the same in every run. Putting quads together needed one repair for six quads: the ROP's queue took two bits of the quad's number (`egi[2:1]` in raster_x.sv, twice; the check `G != 4` too). For four quads the same.
- Blocks of 24 (`BLK = 24`, `blk24.py`): the block's first thread is R29 * 24, a MUL in place of the SHL, no instruction more; the list is the same. All four kernels of the frame have to be changed together.
- Load/store unit taken, 245, vertices / setup: 16 lanes 86 / 94 %, 24 lanes with blocks of 16 86 / 94 % (the kernels take as long as before), blocks of 24 92 / 97 % (kernels' time -14 / -11 %). In the window 83 -> 87 %. In the drawing of 245 the wait for texels grows from 13 to 21 % of the cycles.
- Fewer banks of the shared and the vertex memory (RH = 9 against 29): the same number of cycles in all six scenes.

**The stop after an FRCP** (`rcpcount.py`; 2027-01-02, the circuit with BRV, quads put together, 8 misses, LD4/ST4, 80 MHz against the memory). Four lanes share a reciprocal unit, and no FP instruction issues in the 4 cycles after an FRCP. Idle: cycles in which nothing issues and a warp is held by nothing but that stop, of the picture's time. Bound: `RCP1 = 0`, a unit for every lane: no stop, and the result 4 cycles sooner as well.

| | idle | bound, time |
|---|---:|---:|
| MMD 245 | 0.20 % | -0.50 % |
| MMD 90 | 0.14 % | -0.03 % |
| window (no FRCP) | 0 | 0 |
| terrain | 0.08 % | -2.2 % |
| GTK 3-1 | 3.8 % | -2.8 % |
| GTK 11-1 | 0.97 % | -0.7 % |
| GTK 8 | 1.5 % | -0.4 % |
| GTK 7-1 | 1.9 % | -0.2 % |
| GTK 4-1 | 1.3 % | +0.6 % |

- The five GTK programs are the ones with many reciprocals; together -1.2 %. Not worth a larger unit for MMD or the window.
- Pictures the same in both circuits; the GTK ones are the C++ model's in all 307,200 pixels.
- `RCP1 = 0` with `PXG = 4` prints `SB_ERROR fpr_q, mul_q`: as far as read, the check looks at `rcp_rec` only with RCS, so it takes the pixel unit's stop for a fault.
- FMIN / FMAX as one instruction: one place in MMD's programs (the setup's max(x, 4)), none in the pixels' and the vertices'.

**Reciprocals without the stop, and fewer units** (`reciprocal_goes_on.py N [DIR]`; 2027-01-02, same circuit and ratio). FRCP keeps its own destination while its unit works, so other FP instructions go on. Held are: every FP instruction in the next cycle and in the one where a multiply would meet the result, what is no multiply in the one where it would enter the lanes with it, FP of the same warp and another FRCP until the result is on its way. `N`: lanes a unit (4, 8, 16); FRCP takes N cycles more. Time against today's circuit (a unit for 4 lanes, with the stop):

| | 2 units (N = 8) | 1 unit (N = 16) |
|---|---:|---:|
| MMD 90 | -0.3 % | +0.1 % |
| MMD 245 | -0.4 % | -0.5 % |
| window (no FRCP) | 0 | 0 |
| terrain | -0.6 % | -0.9 % |
| GTK 3-1 | -3.7 % | -2.7 % |
| GTK 4-1 | -2.9 % | -5.1 % |
| GTK 7-1 | -3.6 % | -5.1 % |
| GTK 8 | -2.2 % | -2.5 % |
| GTK 11-1 | -0.5 % | -0.4 % |
| the five GTK programs together | -3.0 % | -3.2 % |

- Pictures right in all nine scenes, no fault from the checks in the circuit.
- More than `RCP1 = 0` brought (GTK -1.2 %), so that was no bound. Why a later result makes some programs faster has not been looked at.
- Synthesis of the whole circuit, nothing routed: N = 16: LUT -120, registers -212, MULTALU27X18 54 -> 48, a BSRAM less. N = 8: LUT -136, registers -145, 54 -> 50, a BSRAM less. The LUTs stay: the multiplications were in DSPs before, and the registers that hand out and collect 16 threads stay whatever the number of units.
- Levels, N = 16: fpw 10, muw 9, rdy_q 10, ibuf_valid 11, as before. Deeper than before: a register of the CPU's DMA (8 -> 9), which this does not touch, and two short ones in fp_exec (1 -> 2). N = 8 came out with several paths a level deeper (nbuf_valid 12 -> 13), from another choice of the synthesis.
- Three forms before it made fpw or rdy_q a level deeper (10 -> 11): the hold of the same warp belongs into the ready bit, and "the unit works" has to be a register.

## One unit for 1/x, 1/sqrt, sqrt, 2^x, log2, sin and cos (2027-01-02; simulated and synthesized, not routed)

`special-functions/`: `sfu.sv` takes the place of the reciprocal unit behind `reciprocal_goes_on.py 16` (`special_functions.py`, a parameter SFU). The instruction is FRCP with a number in ins[34:32]: `FRCP:n.32 rd, rs`, n = 0 1/x, 1 1/sqrt, 2 sqrt, 3 2^x, 4 log2, 5 sin, 6 cos (of x turns: angle / 2 pi). Both multipliers (two DSPs, as before) and the way out are shared; only the table's rows differ (512 rows of 60 bits, two block RAMs instead of one, made by `gen.py`). 16 threads take 19 cycles, three more than the reciprocal unit alone; other instructions go on.

How wrong (a million numbers each; "instructions": the driver's sequences of today, worked out by hand in `abs.cpp`):

| | range | the unit, worst | instructions, worst |
|---|---|---:|---:|
| 1/sqrt(x), relative | 1 .. 4 | 5.1e-6 | 4.8e-5 |
| sqrt(x), relative | 1 .. 4 | 4.3e-6 | 4.8e-5 |
| 2^x, relative | -8 .. 8 | 4.8e-6 | 9.7e-6 |
| log2(x), absolute | 0.7 .. 1.4 | 2.4e-6 | 1.3e-5 |
| log2(x), absolute | 0.001 .. 0.7 | 3.1e-5 | 3.8e-5 |
| sin, cos, absolute | one turn | 3.7e-6 | 1.2e-5, 1.6e-5 |
| sin, relative | 0.0001 .. 0.01 turns | 2.7e-3 | 1.1e-5 |

1/x is today's result bit for bit (every mantissa, 6 million random numbers). Weak: sin of very small angles and log2 very near 1 have a small absolute error but few right digits, and sin / cos are not usable from 2048 turns on. No tan (sin, cos, 1/x and a multiply), no atan.

Size, whole circuit (source of f109):

| | LUT | registers | ALU | MULTALU27X18 | BSRAM |
|---|---:|---:|---:|---:|---:|
| today, a unit every four lanes | 70213 | 46451 | 9664 | 54 | 258 |
| one reciprocal unit | 70077 | 46241 | 9621 | 48 | 257 |
| one unit for all functions | 70605 | 46468 | 9703 | 48 | 258 |

Levels: fpw 10 and muw 9 as today, rdy_q 10 -> 9; the unit itself at most 8 (its rounding), 6 elsewhere. On this source both new circuits came out a level deeper than today's in nbuf_valid (12 -> 13), ibuf_valid (11 -> 12) and a few others, which was not so on f106's source and not in a third synthesis (the shared unit before its leading-zero count was made shorter: nbuf_valid 11): the synthesis' choice, so look at it again when one of them is to be routed.

Checked: each function as an instruction, 4 x 16,384 numbers at four paces of the memory, against the unit alone; 22 random runs of 16 programs (four sets of programs with every function, against the same circuit at the quiet pace; two sets with 1/x only, against today's circuit), 0 words unlike; the nine scenes, the same pictures but for the known pixel of equal depth in 245, which today's circuit changes too. Cycles against today's circuit of the same source (the programs use 1/x only):

| | one reciprocal unit | one unit for all functions |
|---|---:|---:|
| MMD 90 | +0.2 % | 0.0 % |
| MMD 245 | -0.5 % | -0.4 % |
| window | 0 | 0 |
| terrain | -1.7 % | +0.3 % |
| GTK 3-1, 4-1, 7-1, 8, 11-1 together | -3.1 % | -3.1 % |

What the new instructions themselves bring: see "The function unit in Mesa's programs" at the end.

## The reciprocals without the stop, at random (2027-01-02)

`reciprocal-tests/`: `rcp_random.py` makes programs full of reciprocals, with multiplies, additions, conversions, loads of one and two words, TEX.LF and branches right behind them and the shortest wait fields that are right. 16 sets of 16 programs at four paces of the memory (the CPU's port busy in three of them): 62,914,560 words, none unlike today's circuit, no fault from the checks. `cov.py` counts what met: every distance from 2 to 25 cycles behind an FRCP for other warps' multiplies but the two that are held (1 and 14). Five faults put in on purpose (`mut.py`) are all found.

RCN = 0 against the circuit without the change, synthesized: the same number of parts of every kind. `same_netlist_lut.py` (the order of a LUT's inputs does not count) leaves 64 of 117,203 parts, ten of them registers; their inputs are the same functions, 31 in all combinations, 9 (59 to 65 signals) in a million random ones.

## The function unit in Mesa's programs; one unit or two (2027-01-02, simulated and synthesized, not routed)

`special-functions/mesa_special_functions.py DRIVER` puts the instructions into the driver's shader compiler (behind TINYGPU_SFU=1) and into the C++ model (`sfu_model.h`, made by `gen.py`: `sfu.sv` bit by bit, 60 million numbers, 0 unlike). `tri3d.c` draws a ring of 1600 triangles in four usual ways of light. Below 0 the unit now gives what the driver's programs gave: sqrt 0, log2 -infinity.

Cycles of the drawing job on the circuit (512 instructions at most, quiet memory, the memory afterwards the same as the model's word for word), against today's circuit with today's programs. Functions: 1/x and the others for a pixel.

| | functions | instructions (pixel, blend for GTK) | today, cycles | one unit | two units |
|---|---:|---:|---:|---:|---:|
| Blinn-Phong: 3 normalize, a power | 7 | 175 -> 103 | 2,462,640 | -13.6 % | -25.6 % |
| water: 3 waves, a power, fog | 8 | 269 -> 139 | 3,641,136 | -29.4 % | -38.4 % |
| metal (GGX), tone curve, 1 / 2.2 | 18 | 358 -> 194 | 5,194,032 | -4.7 % | -27.4 % |
| colours by vertex, small triangles: pixels | 1 | 31 | 492,000 | +16.9 % | +10.9 % |
| the same, its vertices (waves, 2 normalize) | | 197 -> 73 | 19,632 | -15.4 % | -14.7 % |
| GTK 4-1 | 12 | 390 -> 345 | 3,806,976 | -5.8 % | -6.6 % |
| GTK 8 | 10 | 324 -> 279 | 3,774,432 | -6.3 % | -9.0 % |
| GTK 11-1 | 8 | 375 -> 326 | 4,555,488 | -13.7 % | -15.3 % |
| GTK 11 | 8 | 499 -> 444 | 14,533,968 | -19.9 % | -20.6 % |
| GTK 9 | 3 | 147 | 2,339,616 | -2.8 % | -4.1 % |
| GTK 10 | 3 | 222 | 3,177,552 | -0.9 % | -1.6 % |
| GTK 6-1 | 3 | 218 | 3,415,296 | -1.5 % | -1.5 % |

One unit is the limit of programs with many functions: 19 cycles for 16 threads, busy 3.87 of 4.95 million cycles with the metal. Programs with 1/x only, two units: MMD 90 -0.1 %, MMD 245 -0.2 %, window 0, terrain -2.5 %, GTK 3-1 -2.7 %, 7-1 -4.2 %. The short program over small triangles loses with every unit that does not stop (one reciprocal unit alone: +12.7 %); the unit is busy 37 % of the time there, so it is not the number of units: nearly all of its 31 instructions are floating point, it fills 80 % of the issue slots today, and the core holds every floating-point instruction of the same warp until FRCP's result is there (4 cycles today, 11 or 19 then), also those that do not need it. A bit in FRCP that counts the result as a load's for the wait fields would let them go on: built, see the next section (as a texture, not as a load).

GTK 3-1, 5-1 (blend) and 7-1 come below 512 instructions (473, 444, 440).

Pictures, new against today's programs: GTK 4-1 one pixel of 307,200, GTK 8 72, the 3D ones 83 to 344, by one step of RGB565. One pixel on the edge of a circle (`step(length(..), 0.5)`) changed from wrong to right, as Mesa on the CPU has it. Against Mesa on the CPU the 3D pictures are as far off as before.

Size, whole circuit (source of f109): two units LUT 71165, registers 46738, MULTALU27X18 50, BSRAM 260; against today +952, +287, -4, +2; against one unit +560, +270, +2, +2. The same levels as with one unit.

Checked, two units: each function as an instruction, 4 x 16,384 numbers, and 24 random runs of 16 programs (8 sets with 1/x only against today's circuit, 4 sets with every function at four paces), 0 unlike; one unit with the new values below 0: the same numbers and 6 random runs, 0 unlike.
The scenes with 1/x only give today's pictures; MMD 245 differs from the older reference in the one pixel of equal depth, (423,126), with the value of today's circuit.

## FRCP beside its warp's other instructions; the order of the instructions (2027-01-02, simulated and synthesized, not routed)

`special-functions/frcp_aside.py` (behind `special_functions.py`, one unit or two): an FRCP with ins[35] set is not among the instructions that bits 1:0 of the wait field count, and its warp's other floating-point instructions go on while the unit works. Who reads or writes its register says so with bit 3 = 0, as for a TEX (Mesa's shaders use no TEX). Without the bit everything is as before.

`mesa_special_functions.py`, TINYGPU_SFU: 1 the functions, 2 that bit, 4 a new order of the instructions between branches, after the registers are given (the one whose operands are there first, the longest way to the end before others, FRCPs 60 cycles apart if there is something else to do). 4 alone works on any circuit, today's too.

Cycles of the drawing job against today's circuit with today's programs:

| | order alone, today's circuit | two units | two units, bit and order | one unit, bit and order |
|---|---:|---:|---:|---:|
| Blinn-Phong | -3.4 % | -25.6 % | -27.6 % | -14.2 % |
| water | -2.2 % | -38.4 % | -40.4 % | -30.7 % |
| metal (GGX) | -3.0 % | -27.4 % | -27.9 % | -5.3 % |
| colours by vertex, small triangles | -2.0 % | **+10.9 %** | **-2.3 %** | +5.1 % |
| GTK 4-1 | -2.7 % | -6.6 % | -7.9 % | |
| GTK 8 | -2.4 % | -9.0 % | -11.3 % | -8.0 % |
| GTK 11-1 | -1.3 % | -15.3 % | -16.7 % | -15.1 % |
| GTK 11 | -0.7 % | -20.6 % | -21.1 % | |
| GTK 9 | -4.2 % | -4.1 % | -7.1 % | |
| GTK 10 | -2.6 % | -1.6 % | -4.1 % | |
| GTK 6-1 | -3.1 % | -1.5 % | -4.7 % | |

(The bit without the order: small triangles +2.6 %, metal -28.7 %.) The order changes no pixel of the eleven pictures. MMD, window and terrain, whose programs have no such bit: the same cycles as with two units alone.

Size, whole circuit (source of f109), two units with the bit: LUT 71270, registers 46799, MULTALU27X18 50, BSRAM 260; against today +1057 (1.5 %), +348, -4, +2; against two units without the bit +105, +61. Levels: as today's circuit (rdy_q 10, nbuf_valid 12, ibuf_valid 11, fpw 10, muw 9), only sb_fpq 9 -> 10 and one in the USB part 9 -> 10. A first form, with the FRCP's end looked at in the cycle itself, had rdy_q at 12; now the unit says a cycle ahead whose result comes (`end_n`, `rcx`: registers).

Checked: `reciprocal-tests/rcp_random.py` with BG=1 (four of five FRCPs with the bit, else the same programs) against the same programs without the bit on the circuit without the change: 4 sets of 16 programs at four paces with two units, 4 runs with one unit, 2 runs of programs without the bit, 0 of 21.6 million words unlike. Two planted faults (a branch that does not wait for such an FRCP; the next instruction does not see the one just started) are both found. The pictures of MMD 90, window and terrain at two paces are today's; MMD 245 but for the known pixel of equal depth.

**Before ST4 / LD4 are used in Mesa's programs:** `tg_dep()`, `tg_order()` and `tg_waits()` know the two-word forms only (today's compiler makes no others); the third and fourth register (rt + 2, rt + 3, for a load rd + 2, rd + 3) have to be added to what an instruction reads or writes. And on circuits up to f111 an ST4 directly behind the instruction that writes rt + 2 stores the old value (found and fixed in the source by the main circuit work, 2027-01-02): there one other instruction has to stand between them, also after the reordering.
