# fsproof.sh (Ubuntu-24.04): the switches proved by connections of Gowin's runs ->
# ~/oss/fs/proof.pickle
. "$(dirname "$(readlink -f "$0")")/../lib/env.sh"
date +%T
python3 bitstream/fsproof.py build $F/proof2.pickle d3i b0a b1a b1g b1h b1k d3g d3h z2b y2a e8d \
  > $F/proof.txt 2>&1
mv $F/proof2.pickle $F/proof.pickle
cut -c1-300 $F/proof.txt
date +%T
python3 bitstream/fsproof.py check $F/proof.pickle rt/graph.bin.names rt/o3.net rt/o3_3.route \
  $F/voc.pickle 2>&1 | grep -v '^      ' | cut -c1-300
