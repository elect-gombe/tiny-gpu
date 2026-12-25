# fssim.sh ROUTE RUN [CYCLES] (Ubuntu-24.04): the circuit rebuilt from the file alone (after
# fsall.sh .. sim made the read-back), simulated beside the netlist: function, slow and fast delays,
# random states
. "$(dirname "$(readlink -f "$0")")/../lib/env.sh"
T=$1
R=$2
N=${3:-600}
P=${PERIOD:-20000}
C=gs/fs_$T.sim
b=0 # runs that differ
z=0

python3 bitstream/fsgnet.py $C $H/f_$T.pickle gw/$R/net.vg $H/t8g_tr.pickle $F/g_$R.let.pads \
  $F/$T.dump > $F/$T.gnet 2>&1
grep -E '^SIM|^FROM|rror' $F/$T.gnet | cut -c1-900
if grep -E "^FROM" $F/$T.gnet | grep -q "input on"; then
  echo "an input hangs on a wire that nothing drives"
  z=1
fi

build_gsim ./gsim || exit 9
./gsim $C 2 $N > $F/$T.s0 2>&1 &
./gsim $C 2 $N $P 0 > $F/$T.s1 2>&1 &
./gsim $C 2 $N $P 1 > $F/$T.s2 2>&1 &
wait
NETS=${NETS:-400} ./gsim $C 1 1 > $F/$T.s3 2>&1 || b=1
grep -A5 '^RANDOM' $F/$T.s3 | cut -c1-250
for a in 0 1 2; do
  grep -vE '^RUNNING|^state|^clock' $F/$T.s$a | cut -c1-330 | head -8
  grep -q 'bits that differ 0 in 0' $F/$T.s$a || b=$((b + 1))
done
b=$((b + z))
echo "SIMULATION: runs that differ $b"
exit $b
