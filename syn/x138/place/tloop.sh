#!/bin/sh
# tloop.sh TAG FROM ROUNDS T0 GAIN [SECONDS]: in a directory with net.vg, n and anneal: look for the late paths (sta.py), pull their wires, place
# again from there, and so on; TAG.1 .. are the placements, TAG.log what came of each. LONG, NEAR: see sta.py
D=$(cd "$(dirname "$0")" && pwd); T=$1; cp "$2" $T.0; k=0; : > $T.log; rm -f $T.arc
while [ $k -lt $3 ]; do
  SHOW=0 python3 $D/sta.py net.vg n $T.$k $T.arc $5 | head -1 >> $T.log; j=$((k+1))
  START=$T.$k WT=$T.arc T0=$4 CW0=${CW0:-0.5} ./anneal n $T.$j ${6:-30} 4.5 4.5 ${TGT:-60} | grep '^end' >> $T.log; k=$j
done
SHOW=${SHOW:-8} python3 $D/sta.py net.vg n $T.$k >> $T.log
