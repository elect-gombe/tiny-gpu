# r3m.sh NAME "SEEDS" SECONDS [ENV..] (Ubuntu): the improvement loop with several seeds side by
# side; results rt/m_NAME_SEED.*, best first
. "$(dirname "$(readlink -f "$0")")/../lib/env.sh"
n=$1
seeds=$2
seconds=$3
shift 3

cd ~/place16t/work/rt || exit 1
for f in rroute3.cpp rtime.h rmove.h; do
  [ rroute3 -nt "$S/route/$f" ] || old=1
done
if [ -n "$old" ]; then
  g++ -O3 -march=native -std=c++17 -pthread -o rroute3 "$S/route/rroute3.cpp" || exit 1
fi

export WIRES=$S/rt/wires.txt TIM=$S/rt/$n.tim MV=$S/rt/$n.mv TIMDIR=$S/gsta16
case $n in o8* | e8* | t8*) export TIMDIR=$S/gsta8 ;; esac
[ -s "$S/rt/$n.block" ] && export BLOCKF=$S/rt/$n.block SAFE=1
C=$S/rt/$n.crit0
[ -s "$S/rt/$n.crit1" ] && C=$S/rt/$n.crit1

for q in $seeds; do
  env CRIT="$C" ECO=$seconds SEED=$q ECOSAY=30 SHOW=1 MVOUT="$S/rt/m_${n}_$q.moved" "$@" \
    ./rroute3 graph.bin "$S/rt/$n.net" m_${n}_$q.route ${THREADS:-4} 200 400 > m_${n}_$q.log 2>&1 &
done
wait

for q in $seeds; do
  log=m_${n}_$q.log
  timing=$(grep '^   timing' $log | tail -1 | cut -c12- | cut -d'|' -f1)
  shared=$(grep '^turn' $log | tail -1 | sed -E 's/.*(wires shared.*)/\1/' | cut -c1-60)
  eco=$(grep -E '^ECO [0-9]+ s' $log | tail -2 | head -1 | sed -E 's/\| gpu.*//')
  echo "$n seed $q: $timing | $shared | $eco"
done | sort -t' ' -k5,5gr
