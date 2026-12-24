#!/bin/sh
# Simulates band_host_system (tb_host.v) on the reference scene; compares the frame with
# REFDIR/fb.hex (a gpu-level run_raster.py run of the same scene). Usage: syn/host/sim.sh OUTDIR REFDIR
# TEST=1 syn/host/sim.sh OUTDIR -: compute kernel test (kmatmul.hex, tb_host.v ktest)
# SIM=vl (default) builds with Verilator, SIM=iv with Icarus (sim/vcc, sim/vrun); SIM_TIMEOUT (s, default 900) stops the run
# STATS=1 (from the sources only): the raster unit's quad counters (raster.sv TINYGPU_QSTATS), printed as QUAD lines; run_frame.py shows them
# NET=prj.vo: simulates that netlist instead of the sources (slow: about 800 cycles a second)
# Both build steps are kept for the next run with the same sources (sim/memo.py)
# TEST=2 (run_vtx.py): REFDIR has prog.hex + din.hex; XP passes -P tb.KTHR/KOUT/KOUTN
H=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$H/../.." && pwd)
export PATH="$ROOT/.venv/bin:$PATH" YOWASP_CACHE_DIR="$ROOT/.venv/yowasp-cache"
SD=${SRCDIR:-$ROOT/src}
OUT=$1; REF=$2; mkdir -p $OUT
if [ "${TEST:-0}" = 1 ]; then cp $H/kmatmul.hex $OUT/prog.hex
elif [ "${TEST:-0}" = 2 ]; then [ "$REF" = "$OUT" ] || cp $REF/prog.hex $REF/din.hex $REF/din1.hex $OUT/
elif [ "$REF" != "$OUT" ]; then cp $REF/cmds.txt $REF/prog.hex $OUT/; fi
SRC="$(ls $SD/*.sv | tr '\n' ' ')"
G="-G WARPS_PER_CORE=${WARPS:-3} -G FP_LANES=${FP_LANES:-2} -G LOGIC=1 -G HAS_DIV=0 -G RCP=1 -G DCH=4 -G BHB=3 -G PP=1 -G TCTS=3 -G TCWAYS=1 -G SD_INIT=20 -G RF_BRAM_RS=1 -G RF_BRAM_RT=1 -G ATTR=${ATTR:-1} -G FMA=${FMA:-0} -G SUBMIT=${SUBMIT:-1} -G FP_IREG=${FP_IREG:-1} -G FP_FPIPE=${FP_FPIPE:-2} -G SB=${SB:-0} -G FP16=${FP16:-1} -G FPRF=${FPRF:-0} -G WRD=${WRD:-1} -G VM=${VM:-1} -G HALF=${HALF:-0}${PAR:+ -G PAR=$PAR} -G HASCMP=${HASCMP:-1} -G PAIRS=${PAIRS:-0} -G LIT=${LIT:-$([ "${SHADER:-}" = gtoon ] && echo 1 || echo 0)}"
if [ "${NET:-}" = rtl ]; then   # NET=rtl: the board top from the sources (scan-out running, real SDRAM start), to compare the netlist's cycles with
    GT=$(echo "$G" | sed 's/-G SD_INIT=20//; s/-G RF_BRAM_R[ST]=1//g; s/-G WRD=1//')
    yowasp-yosys -q -p "read_slang -j 1 --top fpga_band_host $GT $SRC $ROOT/syn/gowin_prims.sv $H/spi_host.sv $H/dmem_sd.sv $H/band_host_system.sv $H/fpga_band_host.sv; hierarchy -top fpga_band_host; proc; flatten; setundef -undriven -zero; bwmuxmap; opt_clean; write_verilog -noattr $OUT/top.v" || exit 1
    AO=$(cd "$OUT" && pwd); (cd "$ROOT" && python3 syn/gowin/net_tb.py "$AO/top.v" "$AO") || exit 1
    $ROOT/sim/vcc -g2012 -P tb.TEST=${TEST:-0} ${XP:-} ${XPX:-} -o $OUT/sim $OUT/tb_net.v $OUT/net.v $OUT/prims.v $ROOT/sim/sdram/sdram_model.v || exit 1
elif [ -n "${NET:-}" ]; then    # NET=prj.vo: the netlist of Gowin's place and route (syn/gowin/run.sh) with Gowin's cell models, Icarus
    export SIM=iv
    (cd "$ROOT" && python3 syn/gowin/net_tb.py "$NET" "$(cd "$OUT" && pwd)" \
        "${GOWIN:-/Applications/GowinIDE.app/Contents/Resources/Gowin_EDA/IDE}/simlib/gw2a/prim_sim.v") || exit 1
    $ROOT/sim/vcc -g2012 -P tb.TEST=${TEST:-0} ${XP:-} ${XPX:-} -o $OUT/sim $OUT/tb_net.v $OUT/net.v $OUT/prims.v $ROOT/sim/sdram/sdram_model.v 2>&1 | grep -iE "error" | grep . && exit 1
else
python3 $ROOT/sim/memo.py $OUT/sys.v $SRC $H/spi_host.sv ${DMEM:-$H/dmem_sd.sv} $H/band_host_system.sv -- \
    yowasp-yosys -q -p "read_slang -j 1 -D TINYGPU_STATS ${STATS:+-D TINYGPU_QSTATS} --top band_host_system $G $SRC $H/spi_host.sv ${DMEM:-$H/dmem_sd.sv} $H/band_host_system.sv; hierarchy -top band_host_system; proc; flatten; setundef -undriven -zero; bwmuxmap; opt_clean; write_verilog -noattr $OUT/sys.v" || exit 1
$ROOT/sim/vcc -g2012 -P tb.TEST=${TEST:-0} -P tb.HALF=${HALF:-0} ${XP:-} ${XPX:-} -o $OUT/sim $H/tb_host.v $OUT/sys.v $SD/sdram_ctrl.sv $ROOT/sim/sdram/sdram_model.v || exit 1
fi
cd $OUT && { $ROOT/sim/vrun ./sim || echo "TIMEOUT/error: sim rc=$?"; } | grep -E "PROG|MARK|^QUAD|RESULT|RDBUF|TIMEOUT|rror|ERROR|KERNEL|KTEST|^C"
if [ "${TEST:-0}" = 0 ] && [ "$REF" != "$OUT" ]; then cmp $OUT/fb.hex $REF/fb.hex && echo "FB identical to $REF"; fi
