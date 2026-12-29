#!/bin/bash
# mac20.sh NETLIST WORK [ROUTES]: place and route of the 20K on a Mac alone (README.md, "Macだけで").
#   SEEDS="1 2 3 4" SECS=45 NT=1   placements: their seeds, seconds and threads each; J=4 of them at a time
#   ROUNDS=3                       a seed's repairs after the slots, SECS / 4 each
#   ROUTES (1)                     how many of the best are routed, one after another
#   EDA                            the IDE folder of Gowin (the Education edition does: the synthesis is not its job)
# WORK keeps the preparation (start.db, in/) and is used again as long as the netlist is the same.
set -e
[ $# -ge 2 ] || { sed -n 2,8p "$0"; exit 1; }
P=$(cd "$(dirname "$0")" && pwd); V=$(cd "$(dirname "$1")" && pwd)/$(basename "$1"); mkdir -p "$2"; W=$(cd "$2" && pwd); N=${3:-1}
I=${EDA:-/Applications/GowinIDE.app/Contents/Resources/Gowin_EDA/IDE}; export SECS=${SECS:-45} NT=${NT:-1} P W; cd "$W"; s0=$(date +%s)
say() { echo "[$(( $(date +%s) - s0 )) s] $*"; }
gw() { DYLD_FRAMEWORK_PATH=$I/lib DYLD_LIBRARY_PATH=$I/lib "$I/bin/gw_sh" run.tcl > run.log 2>&1; }
# rq_a1: the register files are read at the edge between, so half a cycle from one clock to the other, no exceptions but those for single pins
export HALF=0; grep -q 'rq_a1' "$V" && HALF=1
# The Education edition (V1.9.11.03) leaves the PLL's delay (5.329 ns) out of every clock, V1.9.12.04 only out of clk_sd and clk_pix; x.sdc makes up for that
sdc() { case "$I" in *Standard*) cat "$P/data/x.sdc";; *) grep -v '^set_clock_latency' "$P/data/x.sdc" | sed 's/-offset 13.996/-offset 8.667/';; esac; }
half() { [ "$HALF" = 1 ] && grep -vE '^set_multicycle_path.*clk_(gpu|ser)\}\] -to \[get_clocks \{clk_(gpu|ser)\}' || cat; }
tcl() { sed 's/^run pnr/set_option -gen_text_timing_rpt 1\nrun pnr/' "$P/data/run.tcl"; }

[ anneal20 -nt "$P/anneal20.cpp" ] || clang++ -O3 -std=c++17 -march=native -ffast-math -o anneal20 "$P/anneal20.cpp"
if ! cmp -s "$V" net.vg || [ ! -f in/groups.pickle ]; then
    # where Gowin puts the pads and the clocks: its own placement, stopped before the routing
    rm -rf st in; mkdir -p st in; cp "$V" net.vg; cp "$V" st/net.vg; cp "$P/data/board.cst" st/x.cst; sdc | half > st/x.sdc
    tcl | sed 's/route_option 2/route_option 0/; s/place_option 1/place_option 0/; s/timing_driven 1/timing_driven 0/' > st/run.tcl
    (cd st; gw & p=$!; while kill -0 $p 2>/dev/null; do sleep 1; if grep -q "Routing Phase 0" run.log; then sleep 1; pkill -P $p; break; fi; done; wait $p || true) 2>/dev/null
    cp st/prj/impl/pnr/net.db start.db; rm -rf st; say "pads and clocks read"
    [ -f "$P/work/delays" ] || { mkdir -p "$P/work"; gunzip -c "$P/data/delays.gz" > "$P/work/delays"; }
    python3 "$P/export20.py" net.vg start.db "$P/work/delays" in > export.log; say "prepared: $(tail -1 export.log)"
fi

# slots PL: legal slots and the timing after them. PL.score: the worst of what is left: within clk_gpu as it is, from clk_gpu to clk_ser less 1 ns, and from
# clk_ser less 1.2 ns (the routing does worse there: a long way to a block RAM or a multiplier)
slots() { python3 "$P/slots20.py" net.vg in $1.pl $1.l.pl $1.cst "$P/data/board.cst" > $1.slots; python3 "$P/check20.py" net.vg in/dt $1.l.pl > $1.check
    awk -v n=$1 -v h=$HALF '/gpu->gpu ends/{a=$5} /gpu->ser ends/{b=$5} /ser->gpu ends/{c=$5} END{x=b-(h?.3:1); m=a<x?a:x; if(c-1.2<m)m=c-1.2; printf "%.3f %s clk_gpu %.3f ns (%.1f MHz), to clk_ser %.3f ns, from it %.3f ns\n", m, n, a, 1000/(15.873-a), b, c}' $1.check > $1.score; }
# a seed: placed, then ROUNDS times a little annealing from the legal placement on (what the slots cost is won back); the best of them counts
one() { n=s$1; export XM=${XM:-$([ $HALF = 1 ] && echo .5 || echo 2)} XN=${XN:-$([ $HALF = 1 ] && echo 2.2 || echo 0)} SEED=$1; ./anneal20 in $n.pl $SECS > $n.log; slots $n; f=$n
    for r in $(seq 1 ${ROUNDS:-3}); do m=${n}r$r; GP=0 START=$f.l.pl CW0=$r CW1=$((r + 3)) T1=.03 ./anneal20 in $m.pl $((SECS / 4)) .15 > $m.log; slots $m; f=$m; done
    sort -rn $n.score ${n}r*.score | head -1 > $n.best; }
export -f one slots; rm -f s*.score s*.best; printf '%s\n' ${SEEDS:-1 2 3 4} | xargs -P ${J:-4} -I{} bash -c 'one {}'
sort -rn s*.best > scores; say "placed"; sed 's/^/    /' scores

# only clocks and resets on the clock network: Gowin fills it with enables and selects, whose way there seems to take longer than its report says
(echo; python3 "$P/local20.py" net.vg | sed 's, //.*,,') > local.cst
head -$N scores | while read -r _ n _; do
    rm -rf r_$n; mkdir r_$n; cp net.vg r_$n/; sdc | half > r_$n/x.sdc; cat $n.cst local.cst > r_$n/x.cst; tcl > r_$n/run.tcl
    (cd r_$n; gw) || true; say "routed $n"; python3 "$P/report20.py" r_$n | sed 's/^/    /'
done
