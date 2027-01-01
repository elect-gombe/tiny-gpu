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
