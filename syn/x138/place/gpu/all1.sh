# all1.sh NAME ROUTE (Ubuntu-24.04): every check of a routing and the circuit for the simulator, side by side
S=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
bash $S/full.sh $1 $2 > ~/oss/rt/$2.all & bash $S/sim.sh $1 $2 > ~/oss/gs/$2.all & wait
cat ~/oss/rt/$2.all; head -2 ~/oss/gs/$2.all | cut -c1-420
