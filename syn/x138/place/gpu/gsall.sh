# gsall.sh SEEDS CYCLES PERIOD NAME.. (Ubuntu): function, slow and fast delays for several circuits, all at once; short summary
W=$(cd "$(dirname "$(readlink -f "$0")")" && pwd); S=$1; C=$2; P=$3; shift 3
for g in "$@"; do
  timeout 900 ~/gs/gsim $W/gs/$g.sim $S $C > ~/gs/$g.f 2>&1 &
  for a in 0 1; do timeout 900 ~/gs/gsim $W/gs/$g.sim $S $C $P $a > ~/gs/$g.$a 2>&1 & done
done; wait
for g in "$@"; do echo "== $g"; for a in f 0 1; do grep -vE '^cells|^RUNNING|^state' ~/gs/$g.$a | cut -c1-330 | head -9; done; done
