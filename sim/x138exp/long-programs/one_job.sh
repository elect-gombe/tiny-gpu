# mqrun.sh SIM JOBDIR : runs one dumped Mesa job; the memory goes through a pipe: its md5 and how it differs from the model's (after.bin)
n=$1; j=$2; r=$OUT/${n}_$(echo $j | tr / _); rm -rf $r; mkdir -p $r; cd $r; for f in frame.hex cmds.txt prog.hex; do ln -s $JOBS/$j/$f .; done; ln -s /dev/null rec.txt
mkfifo mem.hex p2; $CMP p2 $JOBS/$j/after.bin > cmp.txt 2>&1 & (tee p2 < mem.hex | md5sum > md5.txt) & 
timeout 2500 $SIMS/$n/sim > log.txt 2>&1; rc=$?; timeout 2 bash -c ': > mem.hex'; wait; rm -f mem.hex p2
echo "$n $j $rc $(grep MARK log.txt | sed 's/.*cycle=\([0-9]*\).*/\1/' | sed -n '1p;$p' | tr '\n' ' ' | awk '{print $2-$1}') $(cut -c1-12 md5.txt) $(grep 'ERROR\|FAIL\|TIMEOUT' log.txt | grep -vc 'odd address') | $(head -1 cmp.txt | cut -c1-120)"
