#!/bin/sh
# band_host_system of syn/x138 (8 lanes a warp, DDR3 ports): syn/x138/sim.sh OUTDIR, called by run_frame.py with X138=1.
# T, WARPS, CORES, CORE, CWARPS, SLW: the build; LAT, BW: the memory model (cycles; words a cycle)
H=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$H/../.." && pwd); S=$ROOT/syn/host
export PATH="$ROOT/.venv/bin:$PATH" YOWASP_CACHE_DIR="$ROOT/.venv/yowasp-cache"
OUT=$1
SRC="$(ls $ROOT/src/*.sv | tr '\n' ' ')"
G="-G T=${T:-8} -G CORES=${CORES:-1} -G CORE=${CORE:-0} -G CWARPS=${CWARPS:-${WARPS:-4}} -G SLW=${SLW:-9} -G IX=${IX:-9} -G IW=${IW:-32} -G RB=${RB:-5} -G I32=${I32:-0} -G DUAL=${DUAL:-0} -G LEAN=${LEAN:-0} -G CRW=${CRW:-0} -G WARPS_PER_CORE=${WARPS:-4} -G FP_LANES=${FP_LANES:-8} -G LOGIC=1 -G HAS_DIV=0 -G RCP=1 -G BHB=3 -G PP=1 -G TCTS=3 -G RF_BRAM_RS=1 -G RF_BRAM_RT=1 -G ATTR=0 -G FMA=1 -G SUBMIT=0 -G FP_IREG=0 -G FP_FPIPE=3 -G SB=${SB:-2} -G FP16=0 -G FPRF=1 -G WRD=1 -G VM=1 -G HASCMP=0 -G PAIRS=1 -G MCU=${MCU:-0} $([ "${MCU:-0}" = 2 ] && echo "-G CPU_RSTW=${CPU_RSTW:-4} -G CPU_ROM=\"$CPU_ROM\"") -G TILE=${TILE:-0} -G FB_W=$((${TILE:-0} ? 640 : 320)) -G FB_H=$((${TILE:-0} ? 480 : 240))"
yowasp-yosys -q -p "read_slang -j 1 -D TG_BIG -D TINYGPU_STATS ${DEF:-} --top band_host_system $G $SRC $H/spi_host_x.sv $ROOT/syn/host/mcu/rv_pipe.sv $H/dcache_dp.sv $H/dmem_mb.sv $H/tex_cache_w.sv $H/tri_setup.sv $H/raster_x.sv $([ "${MCU:-0}" = 2 ] && echo $H/ae350_stub.v $H/ae350_apb.sv $H/ae350_mem.sv $H/ae350_ddr.sv $H/ae350_cpu.sv) $H/band_host_system.sv; hierarchy -top band_host_system; proc; flatten; setundef -undriven -zero; bwmuxmap; opt_clean; write_verilog -noattr $OUT/sys.v" || exit 1
$ROOT/sim/vcc -g2012 -DSB_SIM ${TBD:-} -P tb.TEST=${TEST:-4} -P tb.WN=${WARPS:-4} -P tb.LAT=${LAT:-24} -P tb.BW=${BW:-4} -P tb.CRW=${CRW:-0} -P tb.DDRP=${DDRP:-0} -P tb.DL=${DL:-22} -P tb.TRB=${TRB:-0} ${XP:-} -o $OUT/sim ${TBF:-$H/tb.v} $OUT/sys.v $H/ddr_model.v $([ "${MCU:-0}" = 2 ] && echo $H/ae350_model.v) $([ "${DDRP:-0}" = 1 ] && echo $H/ddr_ports.sv $H/ddr3_user_model.sv) || exit 1
cd $OUT && { $ROOT/sim/vrun ./sim || echo "TIMEOUT/error: sim rc=$?"; } | grep -E "PROG|MARK|RESULT|RDBUF|TIMEOUT|rror|ERROR|KERNEL|DCACHE|^DT "
