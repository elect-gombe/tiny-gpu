# margins.sh DATA PLACE OUT [STRENGTH] : the extra time of single wires for the f8x circuits (x81.sh and what was late since) -> OUT.json, and with STRENGTH of the measured detours on every wire -> OUT-l.json
cd "$(dirname "$0")"; B=C:/fpga/gpu-place/results; N=/c/fpga/bin/node.exe; . ./x81.sh
$N margin.mjs $1 $B/$2.place empty.json $B/$3.x.json "${K[@]}" 'big\.mem/(k[cd]\d+_)*(l2\.)?x[wb]q_\d.*>.=1.2' 'cache/b1\.c/.*>.*nb\.rmr_\d+_s\d=0.8' 'pk_.*>.*rqn\[\d\]\.k=0.8' 'g_swap\.u_cmp/n\d+_s$>.*xx_=2' 'rqs\[\d\]\.k\..*>.*rqc\[=0.4' 'dmem/(k[cd]\d+_)*ff_go.*>.=1' "${@:5}" 2>&1 | tail -n $((7+$#-4)) | cut -c1-120
$N ease.mjs $1 $B/$3.x.json $B/$3.json 'sd_clk_obuf$' 1; [ -n "$4" ] && $N loads97.mjs $1 $2 $B/$3.json $B/$3-l.json $4; rm -f $B/$3.x.json
