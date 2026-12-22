#!/bin/sh
# Simulates band_host_system (tb_host.v) on the reference scene; compares the frame with
# REFDIR/fb.hex (a gpu-level run_raster.py run of the same scene). Usage: syn/host/sim.sh OUTDIR REFDIR
# TEST=1 syn/host/sim.sh OUTDIR -: compute kernel test (kmatmul.hex, tb_host.v ktest)
# SIM=vl (default) builds with Verilator, SIM=iv with Icarus (sim/vcc, sim/vrun); SIM_TIMEOUT (s, default 900) stops the run
# TEST=2 (run_vtx.py): REFDIR has prog.hex + din.hex; XP passes -P tb.KTHR/KOUT/KOUTN
H=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$H/../.." && pwd)
export PATH="$ROOT/.venv/bin:$PATH" YOWASP_CACHE_DIR="$ROOT/.venv/yowasp-cache"
SD=${SRCDIR:-$ROOT/src}
OUT=$1; REF=$2; mkdir -p $OUT
if [ "${TEST:-0}" = 1 ]; then cp $H/kmatmul.hex $OUT/prog.hex
elif [ "${TEST:-0}" = 2 ]; then [ "$REF" = "$OUT" ] || cp $REF/prog.hex $REF/din.hex $REF/din1.hex $OUT/
elif [ "$REF" != "$OUT" ]; then cp $REF/cmds.txt $REF/prog.hex $OUT/; fi
SRC="$(ls $SD/*.sv | tr '\n' ' ')"
G="-G WARPS_PER_CORE=${WARPS:-3} -G FP_LANES=2 -G LOGIC=1 -G HAS_DIV=0 -G RCP=1 -G DCH=4 -G BHB=3 -G PP=1 -G TCTS=3 -G TCWAYS=1 -G SD_INIT=20 -G RF_BRAM_RS=1 -G RF_BRAM_RT=1 -G ATTR=${ATTR:-1} -G FMA=${FMA:-0} -G SUBMIT=${SUBMIT:-1} -G FP_IREG=${FP_IREG:-1} -G FP_FPIPE=${FP_FPIPE:-2} -G SB=${SB:-0} -G FP16=${FP16:-1} -G FPRF=${FPRF:-0} -G WRD=${WRD:-1} -G VM=${VM:-1} -G HALF=${HALF:-0}"
yowasp-yosys -q -p "read_slang -j 1 -D TINYGPU_STATS --top band_host_system $G $SRC $H/spi_host.sv ${DMEM:-$H/dmem_sd.sv} $H/band_host_system.sv; hierarchy -top band_host_system; proc; flatten; setundef -undriven -zero; bwmuxmap; opt_clean; write_verilog -noattr $OUT/sys.v" || exit 1
$ROOT/sim/vcc -g2012 -P tb.TEST=${TEST:-0} -P tb.HALF=${HALF:-0} ${XP:-} ${XPX:-} -o $OUT/sim $H/tb_host.v $OUT/sys.v $SD/sdram_ctrl.sv $ROOT/sim/sdram/sdram_model.v || exit 1
cd $OUT && { $ROOT/sim/vrun ./sim || echo "TIMEOUT/error: sim rc=$?"; } | grep -E "PROG|MARK|RESULT|RDBUF|TIMEOUT|rror|ERROR|KERNEL|KTEST|^C"
if [ "${TEST:-0}" = 0 ] && [ "$REF" != "$OUT" ]; then cmp $OUT/fb.hex $REF/fb.hex && echo "FB identical to $REF"; fi
