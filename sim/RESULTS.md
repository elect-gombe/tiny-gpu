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
