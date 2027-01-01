# intfix2.sh DATA IN OUT (names in results/) : for f36 and later (pdq behind pend): the whole interrupt chain next to the CPU's input, pend stays where it is
cd "$(dirname "$0")"; T=C:/fpga/gpu-place/results; N=/c/fpga/bin/node.exe; C=sys/mc.chip.cpu; D=$1
L=(); for i in 0 1 2; do L+=("$C/gpi_${i}_s1,$C/gpi_${i}_s2:+1,$C/gpi_${i}_s0"); done; for s in i3 i2 i1; do for i in 0 1 2; do L+=("$C/${s}_${i}_s0"); done; done; L+=("$C/ui_s0" "$C/pdq_0_s0" "$C/pdq_1_s0")
$N gather.mjs $D $T/$2.place $T/$3.place 3 157 "${L[@]}" 2>&1 | grep -E '\->|stays|worst|rror' | cut -c1-150; $N intmore.mjs $D $T/$3.place more-$3.json
