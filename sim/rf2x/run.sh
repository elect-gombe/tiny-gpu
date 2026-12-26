#!/bin/sh
# rf_u2x's block RAMs (Gowin's own simulation model of them, from its installation) against the plain model the simulations use: random reads and writes
set -e
R=$(cd "$(dirname "$0")/../.." && pwd); B=$R/syn/build/rf2x; mkdir -p "$B"
L=${GOWIN:-/Applications/GowinIDE.app/Contents/Resources/Gowin_EDA/IDE}/simlib/gw2a/prim_sim.v
{ echo '`timescale 1ns/1ps'; sed -n '/^module DPB[ (]/,/^endmodule/p' "$L"; } > "$B/dpb.v"
iverilog -g2012 -DTG_GOWIN -s tb -s GSR -o "$B/t" "$R/sim/rf2x/tb_u2x.v" "$B/dpb.v" "$R/src/rf_u2x.sv"
vvp "$B/t" | tee "$B/log"; grep -q 'mismatches=0$' "$B/log"
