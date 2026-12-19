# Warp experiment (feat/warps), 2026-12-19

Config: THREADS_PER_BLOCK=4. Data memory answers after LAT cycles; program memory at once.
Tests: matadd (8 threads = 2 blocks), 4x4 matmul (16 threads = 4 blocks). All runs: errors=0.

## Cycles

| build | matadd L0 | matadd L16 | matmul L0 | matmul L16 |
|---|---|---|---|---|
| 1 core, 1 warp (= original) | 304 | 400 | 2910 | 3486 |
| 1 core, 2 warps | 159 | 227 | 1462 | 1771 |
| 2 cores, 1 warp | 159 | 227 | 1462 | 1771 |

Core 0, matmul L16: cycles where every warp was stuck on memory: 792 of 3486 (1 warp) vs 34 of 1771 (2 warps).
ALU busy cycles: 268 in both (7.7% -> 15.1% of the run).

## Synthesis (yowasp-yosys 0.72, synth_gowin -family gw2a, before place & route, memories external)

| build | LUT4 | ALU cells | LUT+ALU | FF | MULT9X9 | BSRAM |
|---|---|---|---|---|---|---|
| 1 core, 1 warp | 2767 | 484 | 3251 | 1204 | 4 | 0 |
| 1 core, 2 warps | 6206 | 535 | 6741 | 2221 | 4 | 0 |
| 2 cores, 1 warp | 6132 | 953 | 7085 | 2251 | 8 | 0 |

Register files stay in flip-flops, so most of the per-warp cost is registers and their read muxes.

Run: `sh sim/run.sh <NUM_CORES> <WARPS_PER_CORE>` (needs yowasp-yosys and iverilog).

# Pipeline experiment (feat/pipeline), 2026-12-19

`PIPELINE=1` uses `src/core_pipe.sv`: a 4-stage barrel pipeline (ISSUE, READ, EXEC, WB)
shared by all warps. Each warp has at most one instruction in flight and issue rotates
between warps, so back-to-back instructions are always from different warps: no
forwarding and no stall logic. Each warp prefetches PC+1. LDR/STR park the warp at the
LSUs. BSRAM stays unused (reserved for caches / shared textures).

4x4 matmul cycles (all runs errors=0; matadd also correct at every latency):

| build | prog ch | matmul L0 | matmul L16 | Fmax (nextpnr) | time L0 | LUT+ALU | FF | MULT9X9 |
|---|---|---|---|---|---|---|---|---|
| 1 core 1 warp (original) | 1 | 2910 | 3486 | 76.5 MHz | 38.0 us | 3251 | 1204 | 4 |
| 1 core 2 warps (no pipeline) | 1 | 1462 | 1771 | 56.5 MHz | 25.9 us | 6741 | 2221 | 4 |
| pipeline, 2 warps | 1 | 1140 | 1355 | 65.2 MHz | 17.5 us | 6372 | 2153 | 4 |
| pipeline, 4 warps | 1 | 1136 | 1308 | 51.4 MHz | 22.1 us | 12302 | 3982 | 4 |
| pipeline, 4 warps | 4 | 429 | 992 | 51.5 MHz | 8.3 us | 13434 | 4024 | 4 |

- With one program-memory channel the controller hands out one instruction about every
  4 cycles, so 4 warps cannot issue faster than 2. Instruction fetch is the bottleneck.
- Fmax comes from nextpnr-himbaechel (GW2AR-LV18QN88C8/I7) on `syn/fpga_top.sv`, which wraps
  the gpu with a small ROM / RAM; resource counts are the bare gpu from synth_gowin.
- Fmax falls as warps are added: the register-read mux across warps gets wider.

Run: `sh sim/run.sh 1 4 1 4` and `sh syn/run.sh 1 4 1 4` (cores, warps, pipeline, program channels).

# Instruction cache (feat/icache), 2026-12-19

`ICACHE=1` (with `PIPELINE=1`): the per-warp fetchers are replaced by one shared,
direct-mapped instruction cache: 64 lines x (2-bit tag + 16-bit word), one lookup per
cycle round-robin between warps, synchronous read. A miss refills one word through
program port 0 while other warps keep hitting. One program-memory channel, as before.
Yosys mapped the cache to LUT RAM: 20 RAM16SDP4 (3% of the chip's 648). BSRAM: 0.
Both test programs fit in 64 words, so after the first misses every fetch hits.

4x4 matmul (all runs errors=0; matadd also correct at L0..L16):

| build | matmul L0 | matmul L16 | Fmax | time L0 | LUT+ALU | FF | LUT RAM | BSRAM |
|---|---|---|---|---|---|---|---|---|
| pipeline, 2 warps | 1140 | 1355 | 65.2 MHz | 17.5 us | 6372 | 2153 | 0 | 0 |
| pipeline, 2 warps + icache | 749 | 1085 | 64.9 MHz | 11.5 us | 6517 | 2204 | 20 | 0 |
| pipeline, 4 warps | 1136 | 1308 | 51.4 MHz | 22.1 us | 12302 | 3982 | 0 | 0 |
| pipeline, 4 warps + icache | 445 | 1054 | 54.1 MHz | 8.2 us | 13039 | 3965 | 20 | 0 |

With the cache, 4 warps issue 268 instructions in 445 cycles (0.60 per cycle), close to
the 4-channel run (429). At L16 the 4 data-memory channels shared by 16 LSUs become the limit.

Run: `sh sim/run.sh 1 4 1 1 1` and `sh syn/run.sh 1 4 1 1 1`.
