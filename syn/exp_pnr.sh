#!/bin/sh
# Place & route + bitstream for a synthesis made by syn/exp_synth.sh NAME.
# Usage: [FREQ=63] [SEED=1] [CST=file] syn/exp_pnr.sh NAME   -> syn/build/lutexp_NAME/{pnr.log,pnr.json,tiny_gpu.fs}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
export PATH="$ROOT/.venv/bin:$PATH" YOWASP_CACHE_DIR="$ROOT/.venv/yowasp-cache"
OUT=$ROOT/syn/build/lutexp_$1
python3 "$ROOT/syn/lut4ize.py" "$OUT/top.json" "$OUT/top4.json"
yowasp-nextpnr-himbaechel-gowin --json "$OUT/top4.json" --write "$OUT/pnr.json" --device GW2AR-LV18QN88C8/I7 \
  --vopt family=GW2A-18C --vopt cst="${CST:-$ROOT/syn/tangnano20k_hdmi.cst}" --freq ${FREQ:-63} --seed ${SEED:-1} > "$OUT/pnr.log" 2>&1
echo "PNR_EXIT:$?"
grep -E "LUT4:|ALU:|BSRAM:|MULT18X18:|RAM16SDP4:" "$OUT/pnr.log" | head -5
grep -E "Max frequency for clock" "$OUT/pnr.log" | tail -2
grep -E "ERROR|hold" "$OUT/pnr.log" | head -5
if [ -f "$OUT/pnr.json" ] && command -v gowin_pack >/dev/null; then gowin_pack -d GW2A-18C -o "$OUT/tiny_gpu.fs" "$OUT/pnr.json" && echo "PACK ok"; fi
