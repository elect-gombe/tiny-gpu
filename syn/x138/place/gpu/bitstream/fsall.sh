# fsall.sh RUN NAME ROUTE [sim] (Ubuntu-24.04): our routing rt/ROUTE.route of Gowin's run RUN (nets
# rt/NAME.net, made by own1.sh RUN NAME) -> ~/oss/fs/ROUTE.fs, and every check there is.
# A design in which the router moved cells (made ready by fsmprep.sh, which writes rt/NAME.base):
# NAME's own placement is used for our file, the base's for Gowin's.
# Last line: VERDICT, with the number of faults. "sim": also the simulation of the circuit rebuilt
# from the file (function, slow, fast; PERIOD=ps, default 20000)
. "$(dirname "$(readlink -f "$0")")/../lib/env.sh"
R=$1
N=$2
T=$3
P=gw/$R/prj/impl/pnr
V=gw/$R/net.vg
GF=$P/net.fs
NAMES=rt/graph.bin.names
bad=0
t0=$(date +%s)

# B: the design whose placement Gowin's file holds; DBF: the placement table of our file
B=$N
DBF=$P/net.db
MA=
ML=
if [ -s rt/$N.base ]; then
  B=$(cat rt/$N.base)
  DBF=w3d/$N.db
  ML=$F/$T.let
  MA="$ML $H/$N.pickle.net"
fi

for q in $F/g_$R.let $F/$N.pre $H/$N.pickle $H/$N.pickle.net $H/$N.pickle.net.who \
  $H/$B.pickle.net $H/$B.pickle.net.who $DBF rt/$N.net rt/$T.route; do
  if [ ! -s $q ]; then
    echo "missing: $q. First: own1.sh $R $N (or copy the files of the same net list)"
    echo "VERDICT $T: not checked"
    exit 2
  fi
done
if [ ! -s $F/voc.pickle.park ] || [ ! -s $F/proof.pickle ]; then
  echo "missing: fsvoc.sh + fspark.py, fsproof.sh"
  echo "VERDICT $T: not checked"
  exit 2
fi

fail() {
  bad=$((bad + 1))
  why="$why; $1"
}

if [ -n "$MA" ]; then
  echo "== 0 a placement with cells moved away from Gowin's ($B)"
  python3 bitstream/fssafe.py $F/g_$R.let $H/$N.pickle > $F/$T.safe 2>&1 || fail 'the moves'
  cut -c1-500 $F/$T.safe
  python3 slots/slotrule.py $H/$N.pickle | cut -c1-500
fi

echo "== 1 routing against the chip data"
python3 route/rcheck.py $NAMES rt/$N.net rt/$T.route > $F/$T.chk 2>&1
tail -1 $F/$T.chk | cut -c1-200
tail -1 $F/$T.chk | grep -q 'faults none' || fail 'routing'
if [ -s $F/$B.net ]; then
  python3 bitstream/fsadd.py $B rt/$N.net rt/$T.route > $F/$T.add 2>&1
  q=$?
  cut -c1-300 $F/$T.add
  [ $q = 0 ] || fail 'adder inputs'
fi

echo "== 2 writing"
python3 bitstream/letters.py $F/$T.let $H/$N.pickle $V $H/t8g_tr.pickle rt/$T.route $NAMES \
  > $F/$T.lett 2>&1
rm -f $F/$T.fs
python3 bitstream/fswrite.py $GF $F/$N.pre rt/$N.net rt/$T.route $NAMES $F/$T.let $F/g_$R.let \
  $F/$T.fs > $F/$T.write 2>&1
tail -3 $F/$T.write | cut -c1-700
if [ ! -s $F/$T.fs ]; then
  echo "VERDICT $T: no file written"
  exit 1
fi
grep -qE 'WITHOUT|TAKEN|NOT WRITTEN' $F/$T.write && fail 'writing'

echo "== 3 the file itself"
python3 bitstream/fsfile.py $F/$T.fs $GF $F/g_$R.let $ML > $F/$T.file 2>&1 || fail 'the file itself'
cut -c1-300 $F/$T.file

echo "== 4 read back: every table for all input values, every register, every other pin"
if [ ! $F/g_$R.dump -nt bitstream/fsdump.py ]; then
  python3 bitstream/fsdump.py $GF $F/g_$R.dump > /dev/null 2>&1
fi
python3 bitstream/fsdump.py $F/$T.fs $F/$T.dump 2>&1 | tail -2
python3 bitstream/fscheck.py $F/g_$R.dump $F/g_$R.dump $F/g_$R.let $H/$B.pickle.net $NAMES \
  > $F/g_$R.check 2>&1 || fail 'the check finds faults in Gowin own file'
tail -1 $F/g_$R.check | sed "s/^/the same check on Gowin's own file: /"
python3 bitstream/fscheck.py $F/$T.dump $F/g_$R.dump $F/g_$R.let $H/$B.pickle.net $NAMES $MA \
  > $F/$T.check 2>&1 || fail 'read back'
sed -n '/^== cells that moved/,/^== our file/p' $F/$T.check | grep -v '^== our' | cut -c1-300
sed -n '/^== our file/,$ p' $F/$T.check |
  grep -E 'WRONG|DIFFERENT|not known|FAULTS|every input|register' | cut -c1-400

echo "== 5 settings no Gowin file shows"
python3 bitstream/fsvocab.py check $F/voc.pickle $F/$T.fs > $F/$T.voc 2>&1 ||
  fail 'survey broke off'
grep -q 'NEVER SEEN' $F/$T.voc && fail 'settings never seen'
cut -c1-260 $F/$T.voc | head -40

echo "== 6 switches not proved by a connection of Gowin's"
python3 bitstream/fsproof.py check $F/proof.pickle $NAMES rt/$N.net rt/$T.route $F/voc.pickle \
  > $F/$T.proof 2>&1 || fail 'proof broke off'
grep -q '4 NO PROOF' $F/$T.proof && fail 'switches without proof'
cut -c1-260 $F/$T.proof | head -30

if [ "$4" = sim ]; then
  echo "== 7 simulation of the circuit read from the file"
  python3 timing/tm8.py $F/$T.fs $V $DBF top_x138 rt/graph.bin $H/f_$T.pickle 2>&1 |
    grep -E 'connections|rror' | cut -c1-300
  bash bitstream/fssim.sh $T $R || fail 'simulation'
fi

echo "VERDICT $T: checks that failed $bad$why, $(($(date +%s) - t0)) s, file $F/$T.fs"
exit $((bad > 0))
