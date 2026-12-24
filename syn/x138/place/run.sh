#!/bin/sh
# run.sh NETLIST.vg PREV OUTDIR [SECONDS]: own global placement (anneal.cpp), then Gowin's legal placement, routing and bit file, all in OUTDIR.
# PREV: see export.py; next time OUTDIR/n.  PREV = - : OUTDIR/n.pl is there already, go on from it (and from OUTDIR/free).
# Every placement of Gowin's is checked before the routing (hours): if a register is shut off it is done again with fewer constraints.
# Without all this Gowin's placer spreads the 16 lanes over the whole chip and the build does not route.
# PLACE=1 stops before the routing; LIM = seconds at most for one run of Gowin's
D=$(cd "$(dirname "$0")" && pwd); X=$(dirname "$D"); P=$3; mkdir -p "$P"; P=$(cd "$P" && pwd)
IDE=${GOWIN:-/Applications/GowinIDE-Standard.app/Contents/Resources/Gowin_EDA/IDE}
if [ "$2" != - ]; then
  clang++ -std=c++17 -O3 -march=native -ffast-math -w -o "$P/anneal" "$D/anneal.cpp" && python3 "$D/export.py" "$1" "$P/n" "$2" || exit 1
  T0=${T0:-8} "$P/anneal" "$P/n" "$P/n.pl" ${4:-80} ${LC:-4.5} ${FC:-4.5} ${TGT:-60} > "$P/anneal.log" || exit 1
  grep -E 'start|end' "$P/anneal.log"; cp "$1" "$P/net.vg"; : > "$P/free"
fi
cp "$X/x138.sdc" "$P/x.sdc"
cat > "$P/run.tcl" <<E
create_project -name prj -dir $P -pn GW5AST-LV138PG484AC1/I0 -device_version ${DEVV:-C} -force
add_file -type netlist $P/net.vg
add_file -type cst $P/x.cst
add_file -type sdc $P/x.sdc
set_option -output_base_name prj
set_option -timing_driven 1
set_option -place_option 1
set_option -route_option 1
run pnr
E
export DYLD_FRAMEWORK_PATH=$IDE/lib DYLD_LIBRARY_PATH=$IDE/lib
for try in 1 2 3 4 5 6 7 8 9 10; do     # (446, 149, 67, 33 .. shut off; leaving all of the pairs alone at once: 105, and 16 % more wire)
  { cat "$X/x138.cst"; python3 "$D/emit.py" "$P/n" "$P/n.pl" "$P/free"; } > "$P/x.cst"
  rm -rf "$P/prj"; "$IDE/bin/gw_sh" "$P/run.tcl" > "$P/run.log" 2>&1 & p=$!
  t=0; seen=0; again=0
  while kill -0 $p 2>/dev/null; do
    sleep 5; t=$((t + 5)); [ $t -gt ${LIM:-9000} ] && { echo 'time is up'; kill $p; }
    if [ $seen = 0 ] && grep -q 'Placement Phase 3' "$P/run.log"; then seen=1; sleep 5
      python3 "$D/export.py" "$P/net.vg" - "$P/prj/impl/pnr/net.db" "$P/free"; r=$?
      [ $r = 3 ] && again=1; [ $r = 0 ] && [ "${PLACE:-0}" != 1 ] || kill $p; fi
  done
  wait $p 2>/dev/null; echo "try $try: not placed as asked $(grep -c CT1094 "$P/run.log"), left alone $(sort -u "$P/free" | grep -c .)"
  [ $again = 1 ] || break
done
grep -E 'ERROR|%' "$P/run.log" | cut -c1-200 | tail -5
