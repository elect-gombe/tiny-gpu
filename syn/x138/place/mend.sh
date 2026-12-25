#!/bin/sh
# mend.sh IN.pl OUT.pl (in the folder of anneal, n, net.vg; environment SWAP, SDC, LONG as for sta.py): after the annealing, brings the few cells left far from their late paths
# to where the paths are in time (anneal.cpp, REP), first what is late, then with more and more margin. Under a minute.
D=$(cd "$(dirname "$0")" && pwd); TG=$PWD/tg SHOW=0 python3 $D/sta.py net.vg n $1 | head -1; p=$1; k=0
for c in "1.5 60" "2.5 60" "3.5 60" "2 300"; do set -- $1 $2 $c; k=$((k+1))
  TG=$PWD/tg CW0=2 T0=0.02 REP=12 REPM=$3 REPW=$4 START=$PWD/$p PUSH= PUSHW= sh -c 'unset PUSH PUSHW WT; exec ./anneal n mend'$k'.pl 0.01 4.5 4.5 60' | grep mended; p=mend$k.pl; done
mv $p $2; rm -f mend[1-9].pl; SHOW=8 python3 $D/sta.py net.vg n $2
