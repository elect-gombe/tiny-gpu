# waits for f44's netlist to be whole (size still for 30 s), takes it in from f43's placement by connections
cd "$(dirname "$0")"; A=/c/fpga/gpu-place; B=C:${A#/c}; N=/c/fpga/bin/node.exe; P=/c/fpga/bin/python.exe
F=../../../964603044207/scratchpad/fast/pnr/f46d; for i in $(seq 1 1000); do if [ -s $F/net.vg ] && [ -s $F/x.sdc ]; then a=$(stat -c %s $F/net.vg); sleep 30; [ "$a" = "$(stat -c %s $F/net.vg)" ] && tail -c 400 $F/net.vg | grep -q endmodule && break; fi; sleep 10; done
md5sum $F/net.vg; date +%T; L=f45A3; echo "from $L"
SDCST=sdnew/x138_sd.cst SLOW=900 bash take80d.sh f46d qk_r qk f45m $L ddr_f10.ok
mkdir -p match_f46; $P -X utf8 match.py ../eco/rt/qf_r/net.vg $B/data/f45m/names.txt $B/results/$L.place ../eco/rt/qk_r/net.vg match_f46 2>&1 | tail -n 3 | cut -c1-500
MATCH=match_f46 bash prep.sh f46m qk_r f45m ../../results/$L.place "f46d one core of 16 threads, DMA, SD, cache that does not stop, CPU port relay" 2>&1 | grep -E "carried by|placed|two cells|worst|rror|after" | cut -c1-200
cp $A/data/f46m/start.place $A/results/f46m0.0.place; $N sitefix.mjs f46m $B/results/f46m0.0.place $B/results/f46m0.place | grep broken; $N crowd.mjs f46m $B/results/f46m0.place | tail -n 1; grep -n "rvo_" $A/data/f46m/names.txt | tr '\n' ' '; grep "cpu_pll .MDIV" ../eco/rt/qk_r/net.vg
for m in 80:16 75:15; do d=../eco/rt/qk${m%:*}_r; mkdir -p $d; sed "s/\(gc.cpu_pll .MDIV_SEL=\)[0-9]*;/\1${m#*:};/" ../eco/rt/qk_r/net.vg > $d/net.vg; cp ../eco/rt/qk_r/run.tcl $d/; cp ../eco/rt/ow80_r/x.sdc $d/; grep "cpu_pll .MDIV" $d/net.vg; done; diff <(grep -v '^report\|multicycle' ../eco/rt/qk80_r/x.sdc | tr -d '\r' | grep .) <(grep -v ^report $F/x.sdc | tr -d '\r' | grep .) && echo "clocks as theirs"; date +%T; echo TAKEN
