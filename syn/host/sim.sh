#!/bin/sh
# Simulates band_host_system (tb_host.v) on the reference scene; compares the frame with
# REFDIR/fb.hex (a gpu-level run_raster.py run of the same scene). Usage: syn/host/sim.sh OUTDIR REFDIR
# TEST=1 syn/host/sim.sh OUTDIR -: compute kernel test (kmatmul.hex, tb_host.v ktest)
# SIM=vl (default) builds with Verilator, SIM=iv with Icarus (sim/vcc, sim/vrun); SIM_TIMEOUT (s, default 900) stops the run
# STATS=1 (from the sources only): the raster unit's quad counters (raster.sv TINYGPU_QSTATS), printed as QUAD lines; run_frame.py shows them
# NET=prj.vo: simulates that netlist instead of the sources (slow: some hundred cycles a second; NETVL=1: faster)
# NET=cells: the board top from the sources as Gowin's synthesis reads them, so with its models of the cells they name (rf_u2x, ram_be2, frcp_tab ...):
#   the other runs have arrays in their place and cannot see a cell wired wrongly. As fast as from the sources
# TEST=2 (run_vtx.py): REFDIR has prog.hex + din.hex; XP passes -P tb.KTHR/KOUT/KOUTN
H=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$H/../.." && pwd)
export PATH="$ROOT/.venv/bin:$PATH" YOWASP_CACHE_DIR="$ROOT/.venv/yowasp-cache"
SD=${SRCDIR:-$ROOT/src}
OUT=$1; REF=$2; mkdir -p $OUT
if [ "${TEST:-0}" = 1 ]; then cp $H/kmatmul.hex $OUT/prog.hex
elif [ "${TEST:-0}" = 2 ]; then [ "$REF" = "$OUT" ] || cp $REF/prog.hex $REF/din.hex $REF/din1.hex $OUT/
elif [ "$REF" != "$OUT" ]; then cp $REF/cmds.txt $REF/prog.hex $OUT/; fi
SRC="$(ls $SD/*.sv | tr '\n' ' ')"
[ "${RES:-320}" = 640 ] && { XP="${XP:-} -P tb.FBW=640 -P tb.NPIX=307200"; FBG="-G FB_W=640 -G FB_H=480"; }     # RES=640: a frame of 640 x 480
XP="${XP:-} -P tb.TILE=${TILE:-0}"
G="${FBG:-} -G TILE=${TILE:-0} -G TEXQ=${TEXQ:-1} -G RVP=${RVP:-0} -G WARPS_PER_CORE=${WARPS:-3} -G FP_LANES=${FP_LANES:-2} -G LOGIC=1 -G HAS_DIV=0 -G RCP=1 -G DCH=4 -G BHB=3 -G PP=1 -G TCTS=3 -G TCWAYS=1 -G SD_INIT=20 -G RF_BRAM_RS=1 -G RF_BRAM_RT=1 -G ATTR=${ATTR:-1} -G FMA=${FMA:-0} -G SUBMIT=${SUBMIT:-1} -G FP_IREG=${FP_IREG:-1} -G FP_FPIPE=${FP_FPIPE:-2} -G SB=${SB:-0} -G FP16=${FP16:-1} -G FPRF=${FPRF:-0} -G WRD=${WRD:-1} -G VM=${VM:-1} -G HALF=${HALF:-0}${PAR:+ -G PAR=$PAR} -G STQ=${STQ:-1} -G RCP1=${RCP1:-1} -G QF=${QF:-1} -G HQB=${HQB:-5} -G SKIP=${SKIP:-1} -G I32=${I32:-0} -G RF2X=${RF2X:-0} -G HASCMP=${HASCMP:-1} -G PAIRS=${PAIRS:-0} -G SREC=${SREC:-0} -G LIT=${LIT:-$([ "${SHADER:-}" = gtoon ] && echo 1 || echo 0)}"
[ -z "${MCU_INIT:-}" ] || G="$G -G MCU=${MCU:-1} -G MCU_INIT=\"$MCU_INIT\""      # MCU_INIT=file.hex (mcu/mk.sh): the CPU on the chip gives the commands; with XPX="-P tb.MCU=1"
if [ "${NET:-}" = rtl ]; then   # NET=rtl: the board top from the sources (scan-out running, real SDRAM start), to compare the netlist's cycles with
    GT=$(echo "$G" | sed 's/-G SD_INIT=20//; s/-G RF_BRAM_R[ST]=1//g; s/-G WRD=1//')
    yowasp-yosys -q -p "read_slang -j 1 --top fpga_band_host $GT $SRC $ROOT/syn/gowin_prims.sv $H/spi_host.sv $H/mcu/rv_min.sv $H/mcu/rv_pipe.sv $H/dmem_sd.sv $H/band_host_system.sv $H/fpga_band_host.sv; hierarchy -top fpga_band_host; proc; flatten; setundef -undriven -zero; bwmuxmap; opt_clean; write_verilog -noattr $OUT/top.v" || exit 1
    AO=$(cd "$OUT" && pwd); (cd "$ROOT" && python3 syn/gowin/net_tb.py "$AO/top.v" "$AO") || exit 1
    $ROOT/sim/vcc -g2012 -P tb.TEST=${TEST:-0} ${XP:-} ${XPX:-} -o $OUT/sim $OUT/tb_net.v $OUT/net.v $OUT/prims.v $ROOT/sim/sdram/sdram_model.v || exit 1
elif [ -n "${NET:-}" ]; then    # NET=prj.vo: the netlist of Gowin's place and route (syn/gowin/run.sh) with Gowin's cell models, Icarus
    export SIM=iv; AO=$(cd "$OUT" && pwd); LIB="${GOWIN:-/Applications/GowinIDE.app/Contents/Resources/Gowin_EDA/IDE}/simlib/gw2a/prim_sim.v"
    if [ "$NET" = cells ]; then
        NETVL=1; NET=$AO/cells.v; rm -rf "$AO/src"
        PV=$(for x in $(echo "$G" | sed 's/-G//g'); do grep -qE "parameter ${x%%=*} *=" $H/fpga_band_host.sv && echo "$x"; done)
        (cd "$ROOT" && python3 syn/gowin/rtl_src.py "$AO/src" $PV > /dev/null) || exit 1
        { cat "$AO"/src/*.sv; printf '/*\n GSR model\n*/\n'; } > "$NET"
    fi
    (cd "$ROOT" && python3 syn/gowin/net_tb.py "$NET" "$AO" "$LIB") || exit 1
    [ "$NET" = "$AO/cells.v" ] && { sed "s/^    fpga_band_host top (/    GSR GSR (.GSRI(1'b1));\\
&/" $OUT/tb_net.v > $OUT/tb_net1.v && mv $OUT/tb_net1.v $OUT/tb_net.v; }
    if [ "${NETVL:-0}" = 1 ]; then      # NETVL=1: Verilator, with the simple cells written shortly (syn/gowin/net_light.py): several times faster
        export SIM=vl; python3 "$ROOT/syn/gowin/net_light.py" $OUT/prims.v $OUT/pl.v
        verilator --binary --timing -j 2 --top-module tb --timescale 1ns/1ps -Wno-fatal -Wno-lint -Wno-style -Wno-MULTIDRIVEN --output-split 15000 --output-split-cfuncs 5000 -CFLAGS "${VLOPT:--O1}" \
            $(echo "-P tb.TEST=${TEST:-0} ${XP:-} ${XPX:-}" | sed 's/-P tb\./-G/g') --Mdir $OUT/sim.vl -o "$(cd "$OUT" && pwd)/sim" $OUT/tb_net.v $OUT/net.v $OUT/pl.v $ROOT/sim/sdram/sdram_model.v > $OUT/vl.log 2>&1 || { grep '%Error' $OUT/vl.log; exit 1; }
    else iverilog -g2012 -s tb -P tb.TEST=${TEST:-0} ${XP:-} ${XPX:-} -o $OUT/sim $OUT/tb_net.v $OUT/net.v $OUT/prims.v $ROOT/sim/sdram/sdram_model.v 2>&1 | grep -iE "error" | grep . && exit 1; fi
else
# ram_be2.sv: BE_CHECK: an ERROR where a block RAM is written half (I32: always looked at); BE_FAULT=1: such a write does what the GW2AR does
[ "${I32:-0}" = 1 ] && BE_CHECK=1
yowasp-yosys -q -p "read_slang -j 1 -D TINYGPU_STATS ${BE_CHECK:+-D BE_CHECK} ${BE_FAULT:+-D BE_FAULT} ${STATS:+-D TINYGPU_QSTATS} --top band_host_system $G $SRC $H/spi_host.sv $H/mcu/rv_min.sv $H/mcu/rv_pipe.sv ${DMEM:-$H/dmem_sd.sv} $H/band_host_system.sv; hierarchy -top band_host_system; proc; flatten; setundef -undriven -zero; bwmuxmap; opt_clean; write_verilog -noattr $OUT/sys.v" || exit 1
$ROOT/sim/vcc -g2012 -P tb.TEST=${TEST:-0} -P tb.HALF=${HALF:-0} ${XP:-} ${XPX:-} -o $OUT/sim $H/tb_host.v $OUT/sys.v $SD/sdram_ctrl.sv $ROOT/sim/sdram/sdram_model.v || exit 1
fi
cd $OUT && { $ROOT/sim/vrun ./sim || echo "TIMEOUT/error: sim rc=$?"; } | grep -E "PROG|MARK|^QUAD|RESULT|RDBUF|TIMEOUT|rror|ERROR|KERNEL|KTEST|^C|^DBG"
if [ "${TEST:-0}" = 0 ] && [ "$REF" != "$OUT" ]; then cmp $OUT/fb.hex $REF/fb.hex && echo "FB identical to $REF"; fi
