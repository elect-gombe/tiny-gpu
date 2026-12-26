#!/bin/sh
# Usage: sim/video/run_scan.sh FB.hex   (320 x 240 pixels): the 20K's scan-out from the SDRAM to the TMDS symbols and back, with the change to the other frame
set -e
ROOT=$(cd "$(dirname "$0")/../.." && pwd); OUT=$ROOT/sim/build/scan; mkdir -p "$OUT"; cp "$1" "$OUT/fb.hex"; cd "$OUT"
yowasp-yosys -q -p "read_slang -j 1 $ROOT/src/video_dvi.sv $ROOT/src/tmds_tab.sv -G FB_W=320 -G FB_H=240 -G SCALE=2 --top video_dvi; hierarchy -top video_dvi; proc; flatten; opt_clean; write_verilog -noattr vid.v"
"$ROOT/sim/vcc" -g2012 -o simv "$ROOT/sim/video/tb_scan.v" "$ROOT/src/fb_scan.sv" vid.v
"$ROOT/sim/vrun" ./simv > /dev/null
python3 "$ROOT/sim/video/check_scan.py" .
