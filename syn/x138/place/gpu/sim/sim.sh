# sim.sh NAME ROUTE (Ubuntu-24.04): the circuit from our wires, written for the simulator into gs/
. "$(dirname "$(readlink -f "$0")")/../lib/env.sh"
mkdir -p gs
python3 sim/gnet.py gs/$2.sim $H/$1.pickle ${VG:-gw/f4/net.vg} $H/t8g_tr.pickle rt/$2.route \
  rt/graph.bin.names > ~/oss/gs/$2.txt 2>&1
grep -E '^SIM|rror' ~/oss/gs/$2.txt | cut -c1-1200
tail -1 ~/oss/gs/$2.txt | cut -c1-300
