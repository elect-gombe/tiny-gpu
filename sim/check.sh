#!/bin/bash
# Runs the checks of the host build side by side, each in its own directory, and prints one line for each as it ends.
# Usage: [JOBS=4] sim/check.sh [NAME ...]     names below; default all. Logs and outputs: syn/build/check/NAME(.log)
# Textures go straight into the SDRAM model (FASTM = 1 in tb_host.v), except in spi, which sends them over SPI like a real host.
cd "$(dirname "$0")/.." || exit 1
export PATH="$PWD/.venv/bin:$PATH" YOWASP_CACHE_DIR="$PWD/.venv/yowasp-cache"
HOST="SUBMIT=0 HASCMP=0 WARPS=4 FP_LANES=4 FP_FPIPE=3 LFP=10 FMA=1 FPRF=1 SB=2 FP16=0 FP_IREG=0 PAIRS=1 SHADER=gtexi"       # the board build (syn/gowin/run.sh)
R="python3 sim/raster/run_raster.py"
list() { cat <<T
frame0    $HOST python3 syn/host/run_frame.py
frame90   $HOST ROTY=90 python3 syn/host/run_frame.py
frame180  $HOST ROTY=180 python3 syn/host/run_frame.py
frame270  $HOST ROTY=270 python3 syn/host/run_frame.py
toon      $HOST SHADER=gtoon OUTLINE=1.0 SHADOW=1 HANDS=0 python3 syn/host/run_frame.py
self      $HOST SHADER=gtoon OUTLINE=1.0 SHADOW=1 SELF=1 HANDS=0 python3 syn/host/run_frame.py
selfx     $HOST SHADER=gtoon OUTLINE=1.0 SHADOW=1 SELF=1 EXT=1 HANDS=0 python3 syn/host/run_frame.py
shc       python3 tools/shc/test.py
spv       python3 tools/spv/test.py
spvg      python3 tools/spv/test_glsl.py
selfc     $HOST SHC=1 SHADER=gtoon OUTLINE=1.0 SHADOW=1 SELF=1 HANDS=0 python3 syn/host/run_frame.py
selfb     $HOST SHC=1 CULL=1 SHADER=gtoon OUTLINE=1.0 SHADOW=1 SELF=1 HANDS=0 python3 syn/host/run_frame.py
selfh     $HOST CULL=1 SHADER=gtoon OUTLINE=1.0 SHADOW=1 SELF=1 HANDS=0 python3 syn/host/run_frame.py
selfs     $HOST SHC=same SHADER=gtoon OUTLINE=1.0 SHADOW=1 SELF=1 HANDS=0 python3 syn/host/run_frame.py
toonc     $HOST SHC=1 SHADER=gtoon OUTLINE=1.0 SHADOW=1 HANDS=0 python3 syn/host/run_frame.py
toonc3    $HOST SHC=1 SHADER=gtoon OUTLINE=1.0 SHADOW=1 HANDS=0 UNION=0 python3 syn/host/run_frame.py
toon3     $HOST SHADER=gtoon OUTLINE=1.0 SHADOW=1 HANDS=0 UNION=0 python3 syn/host/run_frame.py
setup     $HOST SCENE=many NTRI=400 SIZE=6 python3 syn/host/run_setup.py
single    $HOST PAIRS=0 SCENE=many NTRI=400 SIZE=6 python3 syn/host/run_setup.py
setupm    $HOST SCENE=mmd python3 syn/host/run_setup.py
small     $HOST SCENE=many NTRI=40 SIZE=12 python3 syn/host/run_setup.py
spi       $HOST SCENE=many NTRI=40 SIZE=12 XPX=-P,tb.FASTM=0 python3 syn/host/run_setup.py
vtx       $HOST N=500 python3 syn/host/run_vtx.py
quick     $HOST PAIRS=0 ICFILL=1 TESTS=vtxf,setupf,gtexf,gtexcf,vote python3 sim/quick/run_quick.py
hangs     $HOST python3 sim/hangs/run_hangs.py
rast      A=1 $R
rband     BAND=1 $R
rmany     SCENE=many BAND=1 $R
rfloor    SCENE=floor SHADER=persp BAND=1 $R
rgen      GEN=1 SHADER=gtex BAND=1 SCENE=many $R
T
}
# rvtx, rsetup, rframe0 ...: the same on the board top from the sources (scan-out running)
# nvtx, nsetup, nframe0 ...: the same on the netlist NET (default syn/build/gowin_t2); an hour or more, so only when named
D=$PWD/syn/build/check; mkdir -p "$D"
if [ "$1" = -one ]; then                                      # (one test, called below)
    n=$2; net=
    case $n in rv*|rs*|rfr*) net=NET=rtl; SIM_TIMEOUT=${SIM_TIMEOUT:-36000}; set -- $(list | awk -v n="${n#r}" '$1 == n');;
        n*) net="NET=${NET:-$PWD/syn/build/gowin_t2/prj/impl/pnr/prj.vo}"; SIM_TIMEOUT=${SIM_TIMEOUT:-36000}; set -- $(list | awk -v n="${n#n}" '$1 == n');;
        *) set -- $(list | awk -v n="$n" '$1 == n');; esac
    [ $# -gt 1 ] || { echo "BAD $n: no such test"; exit 0; }
    shift; t0=$(date +%s)
    e=(); while [[ "$1" == [A-Z]*=* ]]; do e+=("${1//,/ }"); shift; done
    env SIM_TIMEOUT=${SIM_TIMEOUT:-1800} OUT="$D/$n" $net "${e[@]}" "$@" > "$D/$n.log" 2>&1; rc=$?
    r=ok; grep -qE 'ERROR|TIMEOUT|Traceback|FAIL|mismatches=[1-9]' "$D/$n.log" && r=BAD
    [ $rc = 0 ] && grep -qE 'mismatches=0|PASS' "$D/$n.log" || r=BAD
    echo "$r $n ($(($(date +%s) - t0)) s) $(grep -hoE 'FRAME .*|done cycles=[0-9]+|^[a-z]+ +cycles [0-9]+|mismatches=[0-9]+|ties=[0-9]+|PASS|ERROR.*|TIMEOUT.*|FAIL.*' "$D/$n.log" | head -14 | tr '\n' ' ' | cut -c1-330)"
    rm -rf "$D/$n"/*.vl; exit 0
fi
[ $# = 0 ] && set -- $(list | awk '{print $1}')
printf '%s\n' "$@" | xargs -P "${JOBS:-4}" -n 1 "$PWD/sim/check.sh" -one | tee "$D/summary.txt"
! grep -q '^BAD' "$D/summary.txt"
