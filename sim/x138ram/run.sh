#!/bin/sh
# The block RAMs raster_x.sv writes out for Gowin, against arrays. Needs Gowin's simulation library: L=.../simlib/gw5a/prim_sim.v
cd "$(dirname "$0")/../.." || exit 1; L=${L:-/Applications/GowinIDE.app/Contents/Resources/Gowin_EDA/IDE/simlib/gw5a/prim_sim.v}; mkdir -p syn/build
{ echo '`timescale 1ns/1ps'; echo '`define TG_GOWIN'; sed -n '/^module eq_ram/,$p' syn/x138/raster_x.sv; } > syn/build/rams.sv
iverilog -g2012 -o syn/build/rams.out -s tb sim/x138ram/tb.sv syn/build/rams.sv "$L" && vvp syn/build/rams.out | grep RAMS
