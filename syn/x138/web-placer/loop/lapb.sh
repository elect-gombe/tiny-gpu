# lapb.sh PLACE DATA NETDIR BOARD FS "NEWGPU .." : lap2 with f10's controller rules, then the .fs and its reports -> results/BOARD/FS.fs, judged at each GPU period with DDR at 100 MHz; and the measured late groups
cd "$(dirname "$0")"; P=/c/fpga/bin/python.exe; export PYTHONIOENCODING=utf-8; R=/c/fpga/gpu-place/results; n=$1
bash lap2.sh $n $2 $3 ${DDR:-ddr_f10.ok} local.cst; g=gw/$n/prj/impl/pnr; [ -f $g/net.fs ] || { echo FAILED; exit 1; }
D=$R/$4; mkdir -p $D; cp $g/net.fs $D/$5.fs; cp $g/net.rpt.txt $g/net.db gw/$n/net.vg gw/$n/x.cst gw/$n/x.sdc gw/$n/run.tcl $D/; gzip -c $g/net.tr > $D/net.tr.gz; (cd $D; md5sum $5.fs | tee $5.fs.md5; grep -m1 UserCode $5.fs)
echo "refused $(grep -cE "CT1094|can't be placed" gw/$n/run.log) errors $(grep -c '^ERROR' gw/$n/run.log)"
$P -X utf8 dspcheck.py gw/$n $g/net.fs
for q in $6; do echo "=== $q ns, DDR 10 ns"; $P -X utf8 atclk.py $g/net.tr $q 12.5 10 | cut -c1-190; done; $P -X utf8 groups.py $g/net.tr '^$' > groups_$n.txt; echo "=== groups"; head -40 groups_$n.txt | cut -c1-260
