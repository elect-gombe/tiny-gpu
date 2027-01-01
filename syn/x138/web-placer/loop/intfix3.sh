# intfix3.sh DATA IN OUT : intfix2.sh for circuits with a fourth interrupt line (f42 and later: i1_3, i2_3, i3_3, gpi_3 and dma.pq3); without one it does what intfix2.sh does
cd "$(dirname "$0")"; A=C:/fpga/gpu-place; T=$A/results; NM=$A/data/$1/names.txt; C=sys/mc.chip.cpu
grep -qx "$C/i3_3_s0" $NM || { bash intfix2.sh "$@"; exit; }
N=/c/fpga/bin/node.exe; L=(); for i in 0 1 2 3; do u=(); for x in gpi_${i}_s1 gpi_${i}_s2:+1 gpi_${i}_s0; do grep -qx "$C/${x%:*}" $NM && u+=("$C/$x"); done; [ ${#u[@]} -gt 0 ] && L+=("$(IFS=,; echo "${u[*]}")"); done
for s in i3 i2 i1; do for i in 0 1 2 3; do L+=("$C/${s}_${i}_s0"); done; done; for x in ui_s0 pdq_0_s0 pdq_1_s0 $(grep -oE "^$C/.*$(grep -q "^$C/.*tpqq" $NM && echo tpqq || echo pq3).*_s[0-9]+$" $NM | sed "s#$C/##"); do grep -qx "$C/$x" $NM && L+=("$C/$x"); done
echo "units ${#L[@]}"; $N gather.mjs $1 $T/$2.place $T/$3.place 3 157 "${L[@]}" 2>&1 | grep -E '\->|stays|worst|rror' | cut -c1-150; $N intmore.mjs $1 $T/$3.place more-$3.json
