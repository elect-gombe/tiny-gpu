#!/bin/sh
# Sites for the block RAMs and multipliers from a search of ours; the rest stays with Gowin's placer. Writes syn/gowin/sites.cst, which syn/gowin/run.sh (RTL=1) uses.
# Usage: [SECS=60] [OUT=file] [SEEDS="1 2"] syn/gowin/place/run.sh NAME      needs a placed syn/build/gowin_NAME (syn/gowin/run.sh)
# 1. export.py: the cells, nets, places and the paths near the limit of the placed build
# 2. anneal: simulated annealing over all cells (wire length, the nets of those paths counting more), a run for each seed side by side; the shortest wins
# 3. emit.py: its sites as constraints (ONLY=all: every other cell too, in a window of +- R tiles: Gowin's router did not end with that)
set -e
ROOT=$(cd "$(dirname "$0")/../../.." && pwd); H=$ROOT/syn/gowin/place
A=$ROOT/syn/build/gowin_$1; O=$A/place; mkdir -p "$O"
clang++ -O3 -std=c++17 -o "$O/anneal" "$H/anneal.cpp"
python3 "$H/export.py" "$A/prj/impl/pnr" "$O/net"
for s in ${SEEDS:-1 2}; do SEED=$s "$O/anneal" "$O/net" "$O/place.$s" ${SECS:-60} > "$O/anneal.$s.log" 2>&1 & done; wait
B=$(for s in ${SEEDS:-1 2}; do echo "$(sed -n 's/^end: wire \([0-9]*\).*/\1/p' "$O/anneal.$s.log") $s"; done | sort -n | head -1 | cut -d' ' -f2)
cat "$O"/anneal.*.log | grep -E "^(cells|end)"; echo "seed $B"
ONLY=${ONLY:-hard} R=${R:-1} python3 "$H/emit.py" "$O/net" "$O/place.$B" > "${OUT:-$ROOT/syn/gowin/sites.cst}"
