# fresh.sh DATA NETDIR TITLE START [PAIR] : a start placement from nothing but the netlist, for a circuit already taken in (prep_DATA, data/DATA): scratch.py, sites for the hard blocks, slots, page data (data/DATA itself is left
# alone: the new page data is data/DATAs), results/START.place. PAIR: unconnected LUT + register may share a slot
cd "$(dirname "$0")"; P=/c/fpga/bin/python.exe; A=/c/fpga/gpu-place; n=$1s; W=prep_$n
[ -d $W ] || cp -r prep_$1 $W; mkdir -p $A/data/$n; cp $A/data/$1/* $A/data/$n/ 2>/dev/null; [ -f $W/rt/npair.before ] || cp $W/rt/npair $W/rt/npair.before; cp $W/rt/npair.before $W/rt/npair; [ -f $W/rt/h.first.pl ] || cp $W/rt/h.pl $W/rt/h.first.pl; cp $W/rt/h.first.pl $W/rt/h.pl
[ -n "$5" ] && { NODIST=1 $P -X utf8 pairup.py $W/rt | tail -1; cp $W/rt/npair $W/rt/npair.before2; }
AL=${AL:-.003} PW=${PW:-1.45} $P -X utf8 -W ignore scratch.py $W/rt ${RO:-34} < /dev/null | grep -vE "^(5|10|15) "
echo 'X none' > $W/prev.names; (cd $W; $P -X utf8 mkhard.py rt | tail -4 | cut -c1-200)
if [ -n "$5" ]; then cp $W/rt/h.pl $W/rt/h.before.pl; $P - $W <<'Q'
import sys; p=sys.argv[1]+'/tools/slots.py'; s=open(p).read(); a="for f in ff: x, s = at[drv[pin[f]['D']]]; w"
if a in s: open(p,'w').write(s.replace(a,"for f in ff: x, s = at.get(drv.get(pin[f].get('D')), at[core[0]]); w"))
Q
cp $W/rt/npair.before $W/rt/npair.first; cp $W/rt/npair.before2 $W/rt/npair.before; $P -X utf8 pairup.py $W/rt ${MORE:-0} 6 | tail -1; cp $W/rt/npair.first $W/rt/npair.before; $P -X utf8 demand.py $W/rt | head -1; fi
bash regen.sh $n $2 "$3" $4; echo FRESH done
