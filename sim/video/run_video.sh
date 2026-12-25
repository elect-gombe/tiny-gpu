#!/bin/sh
# Usage: sim/video/run_video.sh [fb.hex]   (from the repo root; default: the raster sim's output)
# Simulates src/video_dvi.sv on a colour buffer and decodes its TMDS symbols back into a frame.
set -e
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
OUT=$ROOT/sim/build/video; mkdir -p "$OUT"
cp "${1:-$ROOT/sim/build/raster_scene_tex_w4/fb.hex}" "$OUT/fb.hex"
cd "$OUT"
yowasp-yosys -q -p "read_slang -j 1 $ROOT/src/video_dvi.sv $ROOT/src/tmds_tab.sv --top video_dvi; hierarchy -top video_dvi; proc; flatten; opt_clean; write_verilog -noattr vid.v"
"$ROOT/sim/vcc" -g2005 -o simv "$ROOT/sim/video/tb_video.v" vid.v
"$ROOT/sim/vrun" ./simv > /dev/null || { echo "TIMEOUT/sim rc=$?"; exit 1; }
python3 "$ROOT/sim/video/check_video.py" .
