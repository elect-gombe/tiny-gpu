#!/bin/bash
# driver/test/run.sh SIMULATOR [scene ..]: the job test, then scenes on the simulated circuit, all at the same time.
# SIMULATOR: "model": driver/model, a second or two; or the circuit: syn/x138/vsim.sh DIR. TG_WIDE=1: one with 26 address bits (vsim.sh DIR 26); the buffers then lie scattered in 256 MB. Pictures: $OUT/<scene>/gpu.ppm and ref.ppm.
# SIZE=WxH: a picture of another size (up to 1024x1024; the circuit takes it from register 2).
# Scenes: 1 .. 3 one thing each, 0 all of it (about 2 minutes), 4 and above: random draw calls with that seed; 1000 and above: a part of the picture drawn alone, against all of it.
set -e -o pipefail; SIM=$1; [ "$SIM" = model ] || SIM=$(realpath "$1"); shift; cd "$(dirname "$0")"; OUT=${OUT:-$(mktemp -d)}; mkdir -p "$OUT/sh"
gcc -std=gnu11 -O1 -Wall -Wextra -fsanitize=undefined -o "$OUT/job" test_job.c ../common/tg_job.c ../common/tg_dma.c; "$OUT/job"
gcc -std=gnu11 -O2 -Wall -Wextra -fsanitize=undefined,address -o "$OUT/dma" test_dma.c ../common/tg_dma.c; "$OUT/dma" 400
g++ -std=c++20 -O3 -march=native -ffp-contract=off -Wall -Wextra -c -o "$OUT/model.o" ../model/tg_model.cpp
gcc -std=gnu11 -O2 -Wall -Wextra -Wno-unused-parameter -fsanitize=undefined ${SIZE:+-DTG_W=${SIZE%x*} -DTG_H=${SIZE#*x}} -o "$OUT/draw" test_draw.c ws_sim.c ../common/tg_job.c ../user/tg_draw.c "$OUT/model.o" -lm -lstdc++ -lpthread
gcc -std=gnu11 -O2 -Wall -Wextra -Wno-unused-parameter -fsanitize=undefined -o "$OUT/2d" test_2d.c ws_sim.c ../common/tg_job.c ../user/tg_2d.c "$OUT/model.o" -lm -lstdc++ -lpthread
gcc -std=gnu11 -O2 -Wall -Wextra -Wno-unused-parameter -fsanitize=undefined -o "$OUT/copy" test_copy.c ws_sim.c ../common/tg_job.c ../common/tg_dma.c "$OUT/model.o" -lm -lstdc++ -lpthread
# a split in one record or in two: the same numbers in the end
a=$("$OUT/copy" "$OUT" 600 7); b=$(TGM_COPY=7 "$OUT/copy" "$OUT" 600 7); echo "$a"; [ "$a" = "$b" ] || { echo "with TGM_COPY=7 not the same: $b"; exit 1; }
# launches, passes and copies in one job: only on the models of the GPU and the DMA. As lists, with passes by registers, with a DMA that can not merge or not take halves, without one
"$OUT/copy" "$OUT" 1000 1; TG_LIST=0 "$OUT/copy" "$OUT" 400 2; TGM_COPY=1 "$OUT/copy" "$OUT" 400 3 | grep -v refuses; TGM_COPY=3 "$OUT/copy" "$OUT" 400 6 | grep -v refuses; TGM_COPY=0 "$OUT/copy" "$OUT" 1 4 | grep -v refuses; TG_WIDE=1 "$OUT/copy" "$OUT" 400 5 | tail -1
bash shaders.sh "$OUT/sh"
bad=0; pids=()
n=60; [ "$SIM" = model ] || n=3		# the renderer without OpenGL: random rectangles
for k in 11 12; do mkdir -p "$OUT/2d$k"; (r=0; "$OUT/2d" "$OUT/2d$k" "$SIM" $n $k > "$OUT/2d$k/out.txt" 2>&1 || r=$?; echo "== rectangles $k: $r"; tail -1 "$OUT/2d$k/out.txt"; exit $r) & pids+=($!); done
for s in "${@:-1 2 3}"; do for k in $s; do mkdir -p "$OUT/$k"; (r=0; "$OUT/draw" "$OUT/$k" "$SIM" "$OUT/sh" "$k" > "$OUT/$k/out.txt" 2>&1 || r=$?; echo "== scene $k: $r"; grep -v '^  pass' "$OUT/$k/out.txt"; exit $r) & pids+=($!); done; done
for p in "${pids[@]}"; do wait "$p" || bad=1; done; echo "pictures: $OUT"; exit $bad
