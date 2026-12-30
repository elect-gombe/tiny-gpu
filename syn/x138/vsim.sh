#!/bin/bash
# vsim.sh OUTDIR [MA]: the GPU of the board (its parameters, 32 threads) with DDR3 ports as a Verilator program OUTDIR/sim, straight from the sources (no Yosys in between).
# MA: address bits, 21 (8 MB) or 26 (256 MB). It runs in a folder with frame.hex, prog.hex and cmds.txt (driver/test/ws_sim.c makes them) and leaves mem.hex. VERILATOR: the program. About a minute.
# vsim.sh far OUTDIR: tb_cpu_far.sv instead, commands by the CPU's port and the picture on the screen
set -e; far=; [ "$1" = far ] && { far=1; shift; }; H=$(cd "$(dirname "$0")" && pwd); mkdir -p "$1"; O=$(cd "$1" && pwd); M=${2:-21}; V=${VERILATOR:-verilator}
python3 -I - "$H" "$O" "$far" <<'P'
import re, sys, glob, os
H, O, far = sys.argv[1:]; R = os.path.normpath(H + "/../.."); rd = lambda p: open(p).read(); wr = lambda n, s: open(O + "/" + n, "w").write(s)
G = "T(32) CORES(1) CORE(0) CWARPS(8) SLW(10) IX(8) IW(64) RB(5) I32(1) DUAL(0) LEAN(1) CRW(2) WARPS_PER_CORE(8) FP_LANES(32) LOGIC(1) HAS_DIV(0) RCP(1) BHB(3) PP(1) TCTS(3) RF_BRAM_RS(1) RF_BRAM_RT(1) ATTR(0) FMA(1) SUBMIT(0) FP_IREG(0) FP_FPIPE(3) SB(2) FP16(0) FPRF(1) WRD(1) VM(1) HASCMP(0) PAIRS(1) TILE(1) FB_W(640) FB_H(480)"
par = ", ".join("." + x for x in G.split()); t = re.sub(r"\\([\w\[\]\.]+) ", r"\1 ", rd(H + "/tb.v")); a = "band_host_system `SYSP sys ("; assert t.count(a) == 1      # (tb.v has the names of a flattened netlist)
if far: t = "`define SYSP " + par + "\n" + rd(H + "/tb_cpu_far.sv") + re.search(r"^module memarr.*$", t, re.M)[0] + "\n"
else: t = t.replace(a, "band_host_system #(.MA(MA), .MCU(0), " + par + ") sys (")
wr("tb.sv", t); c = rd(R + "/src/core_pipe_wide.sv"); a = "            assign rcp_a = 7'd0;\n"; assert c.count(a) == 1; wr("core_pipe_wide.sv", c.replace(a, ""))        # (in a branch that is not built, but Verilator minds)
g = rd(R + "/src/gpu.sv"); a = "end else if (RA) begin : rast\n"; assert g.count(a) == 1; wr("gpu.sv", g.replace(a, a.replace("rast", "rast_old")))      # (two branches of one name)
f = [O + "/" + os.path.basename(x) if os.path.basename(x) in ("core_pipe_wide.sv", "gpu.sv") else x for x in sorted(glob.glob(R + "/src/*.sv")) if os.path.basename(x) != "raster.sv"]
f += [f"{H}/{x}.sv" for x in "spi_host_x dcache_dp dmem_mb tex_cache_w tri_setup raster_x band_host_system ddr_ports ddr3_user_model ae350_ddr".split()] + ([] if far else [H + "/tb_cpu_load.sv"]) + [R + "/syn/host/mcu/rv_pipe.sv", H + "/ddr_model.v", O + "/tb.sv"]
wr("files.f", "\n".join(f) + "\n")
P
[ -z "$far" ] && D="-DTINYGPU_STATS -GMA=$M -GTEST=5 -GWN=8 -GCRW=2 -GDUMP=1 -GSIMT=2000000000 -GFBW=640 -GNPIX=307200 -GDDRP=1"
nice "$V" --binary --timing -j "${J:-12}" -O3 -CFLAGS -O2 --top-module tb -DTG_BIG -DSB_SIM $D -Wno-fatal -Wno-lint -Wno-style -Wno-MULTIDRIVEN -Wno-WIDTH -Wno-BLKANDNBLK -Wno-USEBEFOREDECL --timescale-override 1ns/1ps --Mdir "$O" -o sim -f "$O/files.f" > "$O/build.log" 2>&1 || { grep -A4 '%Error' "$O/build.log" | head -20; exit 1; }
echo "$O/sim"
