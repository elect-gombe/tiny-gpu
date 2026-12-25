# all1.sh NAME ROUTE (Ubuntu-24.04): every check of a routing and the circuit for the simulator,
# side by side
. "$(dirname "$(readlink -f "$0")")/../lib/env.sh"
bash timing/full.sh $1 $2 > $H/$2.all &
bash sim/sim.sh $1 $2 > ~/oss/gs/$2.all &
wait
cat $H/$2.all
head -2 ~/oss/gs/$2.all | cut -c1-420
