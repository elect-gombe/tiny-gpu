# gsall.sh SEEDS CYCLES PERIOD NAME.. (Ubuntu): function, slow and fast delays for several circuits,
# all at once; short summary
. "$(dirname "$(readlink -f "$0")")/../lib/env.sh"
seeds=$1
cycles=$2
period=$3
shift 3
build_gsim ~/gs/gsim || exit 9
for g in "$@"; do
  timeout 900 ~/gs/gsim gs/$g.sim $seeds $cycles > ~/gs/$g.f 2>&1 &
  for a in 0 1; do
    timeout 900 ~/gs/gsim gs/$g.sim $seeds $cycles $period $a > ~/gs/$g.$a 2>&1 &
  done
done
wait
for g in "$@"; do
  echo "== $g"
  for a in f 0 1; do
    grep -vE '^cells|^RUNNING|^state' ~/gs/$g.$a | cut -c1-330 | head -9
  done
done
