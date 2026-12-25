# read by the shell programs: . lib/env.sh
# S = the folder syn/x138/place/gpu, which is also the current folder afterwards. All work data is
# here: rt/ (nets, routes), gw/ (Gowin's runs), w3d/ (placements), gs/ (circuits for the simulator)
S=$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)
cd "$S" || exit 1
export PYTHONPATH=~/oss/py W=141 # W = wires per tile in the router's graph
H=~/oss/rt                       # designs, reports, timing
F=~/oss/fs                       # bitstreams and what was read from them

# the simulator, built anew when its source is newer
build_gsim() {
  [ "$1" -nt "$S/sim/gsim.cpp" ] || g++ -O3 -march=native -std=c++17 -o "$1" "$S/sim/gsim.cpp"
}
