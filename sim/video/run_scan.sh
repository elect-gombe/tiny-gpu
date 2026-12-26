#!/bin/sh
# Usage: [TILE=1 [W=640]] sim/video/run_scan.sh FB.hex   (320 x 240 pixels, or 640 x 480): the 20K's scan-out from the SDRAM to the TMDS symbols and back, with the change to the other frame
set -e; W=${W:-320}; H=$((W * 3 / 4)); export W; TILE=${TILE:-0}; V=$W; [ $TILE = 0 ] || V=640
ROOT=$(cd "$(dirname "$0")/../.." && pwd); OUT=$ROOT/sim/build/scan$W$TILE; mkdir -p "$OUT"; cp "$1" "$OUT/fb.hex"; cd "$OUT"
yowasp-yosys -q -p "read_slang -j 1 $ROOT/src/video_dvi.sv $ROOT/src/tmds_tab.sv -G FB_W=$V -G FB_H=$((V * 3 / 4)) -G SCALE=$((640 / V)) --top video_dvi; hierarchy -top video_dvi; proc; flatten; opt_clean; write_verilog -noattr vid.v"
"$ROOT/sim/vcc" -g2012 -P tb.TILE=$TILE -P tb.W=$W -P tb.H=$H -o simv "$ROOT/sim/video/tb_scan.v" "$ROOT/src/fb_scan.sv" vid.v
"$ROOT/sim/vrun" ./simv > /dev/null
python3 "$ROOT/sim/video/check_scan.py" .
