#!/bin/bash
# (test.sh -c) scene.sh shaders OUT | scene.sh KERNEL_BUILD OUT SIMULATOR N [wide]: scene N from Linux and without it, each on the simulated circuit; the two pictures have to be the same to the last bit
H=$(cd "$(dirname "$0")" && pwd)
if [ "$1" = shaders ]; then
	O=$2; bash "$H/../shaders.sh" "$O/sh" > /dev/null || exit 1
	exec gcc -std=gnu11 -O2 -Wno-unused-parameter -o "$O/draw" "$H"/../{test_draw,ws_sim}.c "$H"/../../common/tg_job.c "$H"/../../user/tg_draw.c -lm
fi
B=$1 O=$2 SIM=$3 K=$4 X=$5; N="${X}scene$K"; W=$O/$N; MB=8; [ -z "$X" ] || { MB=256; export TG_WIDE=1 DTB=big; }; rm -rf "$W"; mkdir -p "$W/alone"; cp "$O"/sh/*.tgsh "$W/"
python3 -I "$H/bridge.py" "$W" "$SIM" $MB > "$W/bridge.txt" 2>&1 & b=$!
"$O/draw" "$W/alone" "$SIM" "$O/sh" "$K" > "$W/alone.txt" 2>&1 & a=$!
T=580 bash "$H/run.sh" "$B" "$O" "$N" "bridge=1 timeout_ms=400000" "/h/t_scene x x /h $K"; r=$?; touch "$W/stop"; wait $b; wait $a || { echo "without Linux: wrong"; r=1; }
python3 -I - "$W" "$K" <<'P' || r=1
import sys
W, K = sys.argv[1:]; f = open(W + "/fb.raw", "rb").read(); p = open(W + "/alone/gpu.ppm", "rb").read()[-921600:]; bad = 0
for y in range(480):
    for x in range(640):
        c = f[2048 * y + 2 * x] | f[2048 * y + 2 * x + 1] << 8; i = 3 * (640 * y + x); bad += bytes(((c >> 11) * 255 // 31, (c >> 5 & 63) * 255 // 63, (c & 31) * 255 // 31)) != p[i:i + 3]
print(f"{W.split(chr(47))[-1]}: {bad} of 307200 pixels differ from the picture without Linux"); sys.exit(bad > 0)
P
exit $r
