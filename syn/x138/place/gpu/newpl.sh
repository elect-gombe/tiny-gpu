# newpl.sh NAME.. (Ubuntu): slots for placements from the GPU
S=$(cd "$(dirname "$(readlink -f "$0")")" && pwd); for n in "$@"; do bash $S/pl1n.sh $n 2>&1 | tail -3 | cut -c1-260 & done; wait