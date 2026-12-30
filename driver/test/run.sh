#!/bin/bash
# driver/test/run.sh SIMULATOR [scene ..]: the job test, then scenes on the simulated circuit, all at the same time.
# SIMULATOR: "model": driver/model, a second or two; or the circuit: syn/x138/vsim.sh DIR. TG_WIDE=1: one with 26 address bits (vsim.sh DIR 26); the buffers then lie scattered in 256 MB. Pictures: $OUT/<scene>/gpu.ppm and ref.ppm.
# Scenes: 1 .. 3 one thing each, 0 all of it (about 2 minutes), 4 and above: random draw calls with that seed.
set -e; SIM=$1; [ "$SIM" = model ] || SIM=$(realpath "$1"); shift; cd "$(dirname "$0")"; OUT=${OUT:-$(mktemp -d)}; mkdir -p "$OUT/sh"
gcc -std=gnu11 -O1 -Wall -Wextra -fsanitize=undefined -o "$OUT/job" test_job.c ../common/tg_job.c; "$OUT/job"
g++ -std=c++20 -O3 -march=native -ffp-contract=off -Wall -Wextra -c -o "$OUT/model.o" ../model/tg_model.cpp
gcc -std=gnu11 -O2 -Wall -Wextra -Wno-unused-parameter -fsanitize=undefined -o "$OUT/draw" test_draw.c ws_sim.c ../common/tg_job.c ../user/tg_draw.c "$OUT/model.o" -lm -lstdc++ -lpthread
bash shaders.sh "$OUT/sh"
bad=0; pids=()
for s in "${@:-1 2 3}"; do for k in $s; do mkdir -p "$OUT/$k"; (r=0; "$OUT/draw" "$OUT/$k" "$SIM" "$OUT/sh" "$k" > "$OUT/$k/out.txt" 2>&1 || r=$?; echo "== scene $k: $r"; grep -v '^  pass' "$OUT/$k/out.txt"; exit $r) & pids+=($!); done; done
for p in "${pids[@]}"; do wait "$p" || bad=1; done; echo "pictures: $OUT"; exit $bad
