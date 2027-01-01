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
