# sim.sh NAME ROUTE (Ubuntu-24.04): the circuit from our wires, written for the simulator into gs/
S=$(cd "$(dirname "$(readlink -f "$0")")" && pwd); cd $S; export PYTHONPATH=~/oss/py W=141; mkdir -p gs
python3 gnet.py gs/$2.sim ~/oss/rt/$1.pickle ${VG:-gw/f4/net.vg} ~/oss/rt/t8g_tr.pickle rt/$2.route rt/graph.bin.names > ~/oss/gs/$2.txt 2>&1
grep -E '^SIM|rror' ~/oss/gs/$2.txt | cut -c1-1200; tail -1 ~/oss/gs/$2.txt | cut -c1-300
