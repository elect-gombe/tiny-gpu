# judge.sh RUN CPU_NS DATA : every check of a routed run before it may go to the board: clocks, late ends at the real clock, hold, DSP neighbours, controller cells, number, sum. DDR is judged at 10 ns
cd "$(dirname "$0")"; r=$1; g=gw/$r/prj/impl/pnr; P=/c/fpga/bin/python.exe; export PYTHONIOENCODING=utf-8
[ -f $g/net.tr ] || { [ -f $g/net.tr.gz ] && gunzip -k $g/net.tr.gz; }; echo "== $r"; grep "cpu_pll .MDIV" gw/$r/net.vg; md5sum $g/net.fs; grep -m1 UserCode $g/net.fs
grep -E "^ *[0-9]+ +clk_\w+ +[0-9.]+\(MHz\)" $g/net.tr; grep -E "Violated Endpoints" $g/net.tr
for p in 13.3333 12.987 12.5; do echo "-- cpu at $p"; $P -X utf8 atclk.py $g/net.tr $p 12.5 10 | grep -vE "below 0: 0$" | cut -c1-190; done
echo "-- all pairs at $2"; $P -X utf8 atclk.py $g/net.tr $2 12.5 10 | grep "paths" | cut -c1-190
$P -X utf8 dspcheck.py gw/$r $g/net.fs; $P after.py $r ddr_f10y.ok rvo_ > $r.after; (echo "== $r"; cat $r.after) > $r.txt; $P unruled.py $r.txt | head -n 1
grep -E "ERROR|CT1094" gw/$r/run.log | head -n 3; grep -oE "WARN +\([A-Z]+[0-9]+\)" gw/$r/run.log | sort | uniq -c
