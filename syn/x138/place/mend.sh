#!/bin/sh
# mend.sh IN.pl OUT.pl (in the folder of anneal, n, net.vg; environment SWAP, SDC, LONG as for sta.py): after the annealing, brings the few cells left far from their late paths
# to where the paths are in time (anneal.cpp, REP), first what is late, then with more and more margin. Two and a half minutes.
D=$(cd "$(dirname "$0")" && pwd); TG=$PWD/tg SHOW=0 python3 $D/sta.py net.vg n $1 | head -1; p=$1; k=0
# After the last two passes the wiring is taken back (REC seconds: groups go to where their wires are shorter, no path gets under 0.8 ns by it): without that the
# mending cost 6 % more wiring, and the circuit with the DDR3 controller did not route (2,220 nets).
for c in "1.5 60 0" "2.5 60 0" "3.5 60 40" "2 300 60"; do set -- $1 $2 $c; k=$((k+1)); if [ $5 = 0 ]; then unset REC; else export REC=$5; fi
  TG=$PWD/tg CW0=2 T0=0.02 REP=12 REPM=$3 REPW=$4 START=$PWD/$p PUSH= PUSHW= sh -c 'unset PUSH PUSHW WT; exec ./anneal n mend'$k'.pl 0.01 4.5 4.5 60' | grep -E 'mended|wiring back'; p=mend$k.pl; done; unset REC
mv $p $2; rm -f mend[1-9].pl; SHOW=8 python3 $D/sta.py net.vg n $2
