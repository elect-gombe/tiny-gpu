#!/bin/sh
# The 138K memory ports (syn/x138/ddr_ports.sv) by themselves in front of a model of the DDR3 controller, random requests; seeds and waits side by side
cd "$(dirname "$0")/../.." || exit 1; mkdir -p syn/build
one() { d=syn/build/ddro_$1; verilator --binary --timing -j 2 -O3 -Wno-fatal -Wno-lint -Wno-style --top-module tb -DSB_SIM -GNREQ=${NREQ:-1500} -GSEED=$1 -GDL=$2 -GRATE=$3 -Mdir $d sim/x138ddr/tb.sv syn/x138/ddr_ports.sv syn/x138/ddr3_user_model.sv > $d.log 2>&1 || { grep -m9 Error $d.log; return; }
    $d/Vtb | grep -vE '^DT|finish|^- ' | tail -8; rm -rf $d; }
one 1 22 0 & one 2 60 0 & one 3 22 1 & wait
