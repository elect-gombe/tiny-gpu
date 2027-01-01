# Tang Console 138K: history up to 2026-12-29 (the version of 32 threads)

**This page is a record. The circuit of today has 16 threads x 8 warps, runs on the board at 75 MHz and its CPU runs Linux: [architecture-138k.md](architecture-138k.md).**
What follows is as it was written then; "not on the board" and the open problems below are of that time.

GW5AST-138, chip version C. One core of 32 threads x 8 warps, 64 registers, 64-bit instructions, 32-bit integers. The GPU runs at 50 MHz, its register files at 100, the DDR3
controller at 100 and the memory at 400. Goals: 50 MHz, at most 60 % of the logic (82,944), 60 frames a second (833,333 cycles a frame) with toon light and shadows.
**Nothing here has run on the board, and no bit file has been written to it.**

## 2026-12-29: all clocks of the DDR3 version are met

A placement made on a GPU (on a Windows machine) and routed by Gowin V1.9.12.04 there, for the circuit with the 20K's fixes of this day (82,862 logic cells after synthesis):

| `clk_gpu` | `clk_ddr` | `clk_rf` | `clk_pix` | `clk_in` | setup / hold errors |
|---|---|---|---|---|---|
| 52.1 MHz | 104.3 MHz | 112.6 MHz | 48.3 MHz | 130.8 MHz | 0 / 0 |

One run; not routed again on the Mac (same Gowin version and constraints). Still reported: minimum pulse width of `clk_rf` (-0.86 ns, in every build of this day and before);
whether it matters on the board is not known. Nothing has been written to the board. The placement file is not in the repository (its names are the netlist's, the controller's among them).

How: the slots of the GPU's placement (`slots.py`, `LEFT=3 SHR=14`), all `LOC_RESERVE` lines taken out, and in their place

    GROUP a = { "ddr/gw3_top/u_gwmc_top/*_s?" };
    GRP_LOC a R[20:90]C[3:40];
    INS_LOC "ddr/gw3_top/u_ddr_phy_top/u_ddr_phy_wds/u_ddr_phy_cmd_lane/dqs_reg_d_0_s0" R80C18[0][A];
    INS_LOC "ddr/gw3_top/u_ddr_phy_top/u_ddr_phy_wds/u_ddr_phy_cmd_lane/dqs_reg_s0" R80C17[0][A];
    INS_LOC "ddr/gw3_top/u_gwmc_top/gwmc_bank_ctrl/idle2_s0" R29C5[0][A];
    INS_LOC "ddr/gw3_top/u_gwmc_top/gwmc_bank_ctrl/idle3_s0" R29C5[0][B];
    INS_LOC "ddr/gw3_top/u_gwmc_top/gwmc_bank_ctrl/idle1_s0" R30C4[0][A];

The same placement without these lines: `clk_ddr` 95.4, `clk_gpu` 49.9, 229 errors. The GPU placer's input for this circuit is made by `syn/x138/place/gpu32/` of the
branch `place-toolkits` (ed2cfd3). Problems 1 and 2 below are answered by this; what they say about `GRP_LOC` holds for a group of the whole controller, not for this one.

Also new: the compiler of `vulkan-shader` c6318a4 and matrices of 64 bytes (a dance frame 714,171 cycles, the resting pose 650,523; simulation without DDR3 waits,
nothing different from the model), and the 20K's fixes for blocks that are not full and for the phase of the double clock.

## Where it stood on 2026-12-27

| | without DDR3 (`top_x138`) | with DDR3 and HDMI (`top_ddr`) |
|---|---|---|
| routed completely | yes | yes, since 2026-12-27 |
| `clk_gpu`, 50 MHz needed | 52.1 | **40.1** (877 late ends) |
| `clk_rf`, 100 needed | in time | 100.3 |
| `clk_ddr`, 100 needed | - | **37.4** (697 late ends) |
| serializers of the HDMI output | - | in time (+0.38 ns) |
| logic | 78,360 (57 %) | 82,885 after synthesis (59.96 %), 82,674 after routing |
| tiles in use (CLS) | - | 67,671 of 69,120 (98 %) |
| block RAMs / DSP | 329 of 340 / 271.5 of 298 | 337 of 340 / 280.5 of 298 |

Gowin EDA Standard, slow corner, routed for 19.2 ns (52.083 MHz) to have margin at 20 ns.

Frames, simulated with a simple memory model (24 cycles latency, 4 words a cycle) and **not with the DDR3's own waits**; every value compared with the model, 0 wrong:
SPIR-V frame (`skinned.vert`, `cel3d`), resting pose 576,816 cycles (87 frames a second at 50 MHz), a dance frame 696,624 (72). Not included: the shadow map, the
transfer of the bones.

## Open problems

### 1. The controller's LUTs lie all over the chip: `clk_ddr` 37 MHz

Its registers stay in the 11 columns kept for it (3 of 5,127 outside), its LUTs do not. 25,863 slots hold one register of the GPU and no LUT of ours; 921 of them have someone
else's LUT (124 of these are inverters of our own), so up to about 800 of the controller's are there. The worst path goes from column 12 to 111,
back to 46, on to 146 and back to 13.

`LOC_RESERVE R..C..[k][s]-LUT;` closes such a LUT. Gowin's reader takes single lines and 47 of one kind of slot together, but crashed on the first 300. That set had not been
sorted by kind; chains' head tiles (1,059 of the slots) are the first suspects, since other forms crash there too.
Next: find the kinds that crash, close the others in `place/slots.py`, look at the placement (`PLACE=1`) before an hour of routing.

### 2. The GPU loses 9 MHz between the estimate and the routing

`place/sta.py` gives 49.4 MHz for the placement, Gowin's report 40.1. The difference is in nets that take detours: 18.8 ns from R9C20 to R74C159, 14.6 ns from R104C132 to a
block RAM in row 100. 98 % of the tiles are in use, and the controller's LUTs of problem 1 take room and wires in the middle.
Next: solve problem 1 first and measure again; if detours stay, give the routed delays back to the placement as weights. In the estimate itself only `ports/ds_*` > `dmem/got_*`
is late (-0.24 ns).

### 3. No room left

59 logic cells to the limit, 3 block RAMs, 2 % of the tiles. A new function has to replace something.

### 4. Before the board

- 128 block RAMs write through both ports. On the 20K one of that kind flipped a bit when both ports wrote at once: test this first.
- Measure a frame behind the real DDR3 ports, with refresh and turn-around.
- Simulate the netlist of the build, as is done for the 20K.
- The clock crossings of the controller to the memory's clock are left out of the timing analysis, as in Sipeed's examples.

### 5. Software not taken over yet

Taken over on 2026-12-29 (see above). Launch addresses given as constants have to be in the state's
`launch`: past 16 constants they were read from memory never written, which the comparison with the model does not show.

### 6. Not merged with `speed`

The branch left `speed` eight commits ago; both sides changed 12 files (`core_pipe_wide.sv`, `gpu.sv`, `raster.sv`, `band_ctl.sv`, `syn/host`, `sim`). `speed` has fixes for deadlocks and for faults
seen on the 20K's board; which of them the 138K needs has to be looked at one by one when merging.

## What was learned about Gowin's tools

- **No `GROUP` / `GRP_LOC` on the encrypted DDR3 controller.** The router then ends in "DesRoute failed" even for the controller alone. Close the rest of the chip instead (`LOC_RESERVE`).
- Reader crashes on `LOC_RESERVE` for: a pair or tile with a cell of ours in it (also with `-REG`), a slot asked for by two cells (LUT and multiplexer), an empty slot in the tile of a
  chain's head. So `slots.py` closes slot by slot, leaves the multiplexers' open, and fills slots 6 and 7 beside chains and LUT RAMs with LUTs of ours. (Before that, 430 registers and
  about 180 LUTs of the controller went there.)
- With `-REG` on a LUT RAM's tile the RAM is not placed as asked.
- 3,851 of the controller's registers behind LUTs of ours went with a build that did not route. `run.sh` counts them and stops before the routing.
- The controller's module name starts with `~`. The reader of the netlist skipped it, and the placement did not know there was a controller; the same went for the `OSER10` cells.
- The controller needs about 5,200 slots, not one for each of its 6,700 cells. Room for it is dear: 15 columns more than doubled the overload of the wiring in a short placement
  (43,627 -> 95,739).

Overload in the short placements (150 s, wiring only; wires over the limit when every net is laid once, `groute` 52 44 1), by the columns kept for the controller:

| 0 | 8 | 11 | 15 |
|---|---|---|---|
| 55,461 | 74,176 | 74,483 | 108,692 |

It is a guide only: a full placement at 76,708 did not route and one at 79,519 did. The one of the table at the top has 64,005.

## Building it

    T=32 WARPS=8 FP_LANES=32 IW=64 I32=1 GRP=1 LEAN=1 CRW=2 IX=8 DDR=1 SDC=x138_swap.sdc syn/x138/syn.sh NAME

Placement: `LEFT=14 SHR=14 LEFTB=20 SWAP=1 CST=x138_ddr.cst SDC=x138_ddr.sdc`, `export.py`, then four runs of `anneal` (450 s from T0=60 by wiring; 500, 500 and 400 s with `TG` from `sta.py`,
T0=5, 4, 3, CW0=0.3, 0.4, 0.6, MARG=1.2, 1.3, 1.3), `mend.sh`, and the wiring taken back once with prices for crowded places. Then `PER=19.2 run.sh net.vg - DIR`. About 70 minutes in all.
