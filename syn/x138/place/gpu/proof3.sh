# proof3.sh : the switches proved by connections of Gowin's, built again with the runs on our own placements (RUNS..)
S=$(cd "$(dirname "$(readlink -f "$0")")" && pwd); cd $S; export PYTHONPATH=~/oss/py W=141; F=~/oss/fs; H=~/oss/rt; date +%T
for r in "$@"; do [ -f $H/sdfcmp_$r.pickle ] || HOLD=0 NAMES=rt/graph.bin.names python3 sdfcmp.py $r > $H/sdfcmp_$r.txt 2>&1; ls -la $H/sdfcmp_$r.pickle; done; date +%T
python3 fsproof.py build $F/proof3.pickle d3i b0a b1a b1g b1h b1k d3g d3h z2b y2a e8d "$@" > $F/proof3.txt 2>&1; tail -2 $F/proof3.txt | cut -c1-300
[ -s $F/proof3.pickle ] && { [ -f $F/proof_0840.pickle ] || cp $F/proof.pickle $F/proof_0840.pickle; cp $F/proof3.pickle $F/proof.pickle; }; date +%T