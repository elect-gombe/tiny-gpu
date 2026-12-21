#!/bin/sh
# Simulates band_host_system (tb_host.v) on the reference scene; compares the frame with
# REFDIR/fb.hex (a gpu-level run_raster.py run of the same scene). Usage: syn/host/sim.sh OUTDIR REFDIR
# TEST=1 syn/host/sim.sh OUTDIR -: compute kernel test (kmatmul.hex, tb_host.v ktest)
# SIM=vl (default) builds with Verilator, SIM=iv with Icarus; SIM_TIMEOUT (s, default 900) stops the run
# TEST=2 (run_vtx.py): REFDIR has prog.hex + din.hex; XP passes -P tb.KTHR/KOUT/KOUTN
H=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$H/../.." && pwd)
export PATH="$ROOT/.venv/bin:$PATH" YOWASP_CACHE_DIR="$ROOT/.venv/yowasp-cache"
SD=${SRCDIR:-$ROOT/src}
OUT=$1; REF=$2; mkdir -p $OUT
if [ "${TEST:-0}" = 1 ]; then cp $H/kmatmul.hex $OUT/prog.hex
elif [ "${TEST:-0}" = 2 ]; then [ "$REF" = "$OUT" ] || cp $REF/prog.hex $REF/din.hex $REF/din1.hex $OUT/
elif [ "$REF" != "$OUT" ]; then cp $REF/cmds.txt $REF/prog.hex $OUT/; fi
SRC="$(ls $SD/*.sv | tr '\n' ' ')"
G="-G WARPS_PER_CORE=3 -G FP_LANES=2 -G LOGIC=1 -G HAS_DIV=0 -G RCP=1 -G DCH=4 -G BHB=3 -G PP=1 -G TCTS=3 -G TCWAYS=1 -G SD_INIT=20 -G RF_BRAM_RS=1 -G RF_BRAM_RT=1 -G ATTR=${ATTR:-1} -G FMA=${FMA:-0} -G SUBMIT=${SUBMIT:-1} -G FP_IREG=${FP_IREG:-1} -G FP_FPIPE=${FP_FPIPE:-2} -G SB=${SB:-0} -G FP16=${FP16:-1} -G FPRF=${FPRF:-0}"
yowasp-yosys -q -p "read_slang -j 1 -D TINYGPU_STATS --top band_host_system $G $SRC $H/spi_host.sv $H/dmem_sd.sv $H/band_host_system.sv; hierarchy -top band_host_system; proc; flatten; setundef -undriven -zero; bwmuxmap; opt_clean; write_verilog -noattr $OUT/sys.v" || exit 1
TBF="$H/tb_host.v $OUT/sys.v $SD/sdram_ctrl.sv $ROOT/sim/sdram/sdram_model.v"
if [ "${SIM:-vl}" = vl ]; then
    # Verilator (default): -P tb.X=V becomes -GX=V; the binary is $OUT/sim like the Icarus one
    GP=$(echo "-P tb.TEST=${TEST:-0} ${XP:-} ${XPX:-}" | sed -E 's/-P +tb\.([A-Za-z0-9_]+)=/-G\1=/g')
    verilator --binary --timing -O3 -j 0 --top-module tb --timescale 1ns/1ns -Wno-fatal -Wno-lint -Wno-style \
        $GP --Mdir $OUT/vl -o ../sim $TBF > $OUT/vl.log 2>&1 || { tail -30 $OUT/vl.log; exit 1; }
else
    iverilog -g2012 -P tb.TEST=${TEST:-0} ${XP:-} ${XPX:-} -o $OUT/sim $TBF || exit 1
fi
cd $OUT && { if [ "${SIM:-vl}" = vl ]; then RUN=./sim; else RUN="vvp -n sim"; fi; perl -e 'alarm shift; exec @ARGV' ${SIM_TIMEOUT:-900} $RUN || echo "TIMEOUT: sim stopped (rc=$?, limit ${SIM_TIMEOUT:-900} s)"; } | grep -E "PROG|MARK|RESULT|RDBUF|TIMEOUT|rror|KERNEL|KTEST|^C"
if [ "${TEST:-0}" = 0 ] && [ "$REF" != "$OUT" ]; then cmp $OUT/fb.hex $REF/fb.hex && echo "FB identical to $REF"; fi
