# setup.sh (Ubuntu): unpacks the input of the GPU placer for the 16-thread circuit: gsta_w/ (groups,
# nets, distances), gsta16/ (timing graph), work16/ (circuit, carry chains, control sets), w3d/casc
. "$(dirname "$(readlink -f "$0")")/../lib/env.sh"
set -e
(cd data && sha256sum -c --quiet SHA256SUMS)
tar xJf data/gpu16.tar.xz
gunzip -c ../data/net.vg.gz > work16/net.vg
python3 - << 'P'
import sys

sys.path.insert(0, 'lib')
from netlist import full_name, read_netlist

cells = read_netlist('work16/net.vg').cells
open('gsta_w/names', 'w').write('\n'.join(map(full_name, cells)) + '\n')
print('cells', len(cells))
P
