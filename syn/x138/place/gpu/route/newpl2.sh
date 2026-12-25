# newpl2.sh NAME.. (Ubuntu-24.04): nets, timing and moving data of these placements
. "$(dirname "$(readlink -f "$0")")/../lib/env.sh"
for n in "$@"; do
  bash route/pl2n.sh $n 2>&1 | tail -4 | cut -c1-160 &
done
wait
bash route/rtx2.sh "$@"
