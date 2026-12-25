# newpl.sh NAME.. (Ubuntu): slots for placements from the GPU
. "$(dirname "$(readlink -f "$0")")/../lib/env.sh"
for n in "$@"; do
  bash slots/pl1n.sh $n 2>&1 | tail -3 | cut -c1-260 &
done
wait
