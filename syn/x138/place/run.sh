#!/bin/sh
# run.sh NETLIST.vg PREV OUTDIR [SECONDS]: own global placement (anneal.cpp, 9 minutes), then Gowin's legal placement, routing and bit file, all in OUTDIR.
# PREV: see export.py; next time OUTDIR/n.  PREV = - : OUTDIR/n.pl is there already, go on from it (and from OUTDIR/free).
# Every placement of Gowin's is checked before the routing (hours): if a register is shut off it is done again with fewer constraints.
# Without all this Gowin's placer spreads the 16 lanes over the whole chip and the build does not route.
# PLACE=1 stops before the routing; TD=0 routes without regard to the timing; RO = route_option (1 took 4 h 28 min where 0 took 16 min); LIM = seconds at most for one run of Gowin's
D=$(cd "$(dirname "$0")" && pwd); X=$(dirname "$D"); P=$3; mkdir -p "$P"; P=$(cd "$P" && pwd)
IDE=${GOWIN:-/Applications/GowinIDE-Standard.app/Contents/Resources/Gowin_EDA/IDE}
if [ "$2" != - ]; then
  clang++ -std=c++17 -O3 -march=native -ffast-math -w -o "$P/anneal" "$D/anneal.cpp" && python3 "$D/export.py" "$1" "$P/n" "$2" || exit 1
  cp "$1" "$P/net.vg"; : > "$P/free"; an() { "$P/anneal" "$P/n" "$P/$1" $2 ${LC:-4.5} ${FC:-4.5} ${TGT:-60} > "$P/anneal.log" && grep -E 'start|end|no ' "$P/anneal.log"; }
  export NT=${NT:-6}
  # first by the wiring alone, then twice with the late paths looked after (LONG: names of the nets Gowin put on its long lines, see sta.py)
  T0=${T0:-15} an a.pl ${4:-110} && python3 "$D/sta.py" "$P/net.vg" "$P/n" "$P/a.pl" && TG="$P/tg" SHOW=0 python3 "$D/sta.py" "$P/net.vg" "$P/n" "$P/a.pl" > /dev/null || exit 1
  export TG="$P/tg" TN=300 TGAIN=3 TSTEP=.03
  START="$P/a.pl" T0=8 CW0=0.2 MARG=1 an b.pl 240 && START="$P/b.pl" T0=5 CW0=0.4 MARG=1.2 an n.pl 170 || exit 1
  unset TG; SHOW=6 python3 "$D/sta.py" "$P/net.vg" "$P/n" "$P/n.pl"
fi
# PER: route for a shorter period than 20 ns (19.2), what is left over at 20 is margin
sed "s/-period 20 -waveform {0 10}/-period ${PER:-20} -waveform {0 $(echo "${PER:-20} / 2" | bc -l | cut -c1-6)}/" "$X/${SDC:-x138.sdc}" > "$P/x.sdc"
cat > "$P/run.tcl" <<E
create_project -name prj -dir $P -pn GW5AST-LV138PG484AC1/I0 -device_version ${DEVV:-C} -force
add_file -type netlist $P/net.vg
add_file -type cst $P/x.cst
add_file -type sdc $P/x.sdc
set_option -output_base_name prj
set_option -timing_driven ${TD:-1}
set_option -place_option 1
set_option -route_option ${RO:-0}
run pnr
E
export DYLD_FRAMEWORK_PATH=$IDE/lib DYLD_LIBRARY_PATH=$IDE/lib
for try in $(seq ${TRIES:-10}); do was=$(sort -u "$P/free" | wc -l)     # (446, 149, 67, 33 .. shut off; leaving all of the pairs alone at once: 105, and 16 % more wire)
  { cat "$X/${CST:-x138.cst}"; grep -q "AE350_SOC" "$P/net.vg" && grep -q "cpu_pll" "$P/net.vg" && ! grep -q cpu_pll "$X/${CST:-x138.cst}" && cat "$X/x138_cpu.cst"; python3 "$D/slots.py" "$P/net.vg" "$P/n" "$P/n.pl" "$P/free"; } > "$P/x.cst"
  rm -rf "$P/prj"; "$IDE/bin/gw_sh" "$P/run.tcl" > "$P/run.log" 2>&1 & p=$!
  t=0; seen=0; again=0
  while kill -0 $p 2>/dev/null; do
    sleep 5; t=$((t + 5)); [ $t -gt ${LIM:-9000} ] && { echo 'time is up'; kill $p; }
    if [ $seen = 0 ] && grep -q 'Placement Phase 3' "$P/run.log"; then seen=1; sleep 5
      python3 "$D/export.py" "$P/net.vg" - "$P/prj/impl/pnr/net.db" "$P/free" "$P/n.pl"; r=$?
      [ $r = 3 ] && again=1; [ $r = 0 ] && [ "${PLACE:-0}" != 1 ] || kill $p; fi
  done
  wait $p 2>/dev/null; echo "try $try: not placed as asked $(grep -c CT1094 "$P/run.log"), left alone $(sort -u "$P/free" | grep -c .)"
  grep -q 'License verification failed' "$P/run.log" && { echo 'no answer from the licence server, once more'; sleep 30; continue; }
  [ $again = 1 ] || break
  [ $(sort -u "$P/free" | wc -l) = $was ] && { echo 'the same registers again: stopped'; break; }
done
grep -E 'ERROR|%' "$P/run.log" | cut -c1-200 | tail -5
