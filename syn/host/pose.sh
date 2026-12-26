#!/bin/sh
# Frames of a motion for run_frame.py's POSE=, from mmd-idf's PC build (bones, IK, morphs and physics are computed there).
#   syn/host/pose.sh OUTDIR SECOND [SECOND ...]      -> OUTDIR/f<SECOND>.txt
#   VMD=dance.vmd CAMERA=cam.vmd syn/host/pose.sh ...    another motion for the same model (default: the one in model1052.h)
#   COUNT=121 syn/host/pose.sh ...     so many frames in a row (1/30 s each): OUTDIR/s<SECOND>_000.txt, _001 .. (for mcu/anim.py)
# Works on copies in OUTDIR/build; mmd-idf and esp32_mmd_src stay as they are. WARM=n: the nth frame drawn from there on, so the physics has settled (31, as in docs/speed.md 35)
set -e
[ $# -ge 2 ] || { sed -n 2,7p "$0"; exit 1; }
mkdir -p "$1"; OUT=$(cd "$1" && pwd); shift
TOP=$(cd "$(dirname "$0")" && pwd)
while [ ! -d "$TOP/mmd-idf" ] || [ ! -d "$TOP/esp32_mmd_src" ]; do TOP=$(dirname "$TOP"); [ "$TOP" != / ] || { echo "mmd-idf and esp32_mmd_src not found"; exit 1; }; done
B=$OUT/build; mkdir -p "$B/png"; cp "$TOP"/esp32_mmd_src/main/*.[ch]pp "$TOP"/esp32_mmd_src/main/*.h "$B/"
if [ -n "$VMD" ]; then
    python3 -I "$TOP/mmd-idf/tools/pmx2h.py" "$(ls "$TOP"/mmd-idf/model_src/*/*1.032.pmx)" "$B/model1052.h" --vmd "$VMD" ${CAMERA:+--camera "$CAMERA"}
fi
python3 - "$B/3dmain.cpp" <<'P'
import sys
s = open(sys.argv[1]).read(); k = "    //頂点データを変換\n"
assert s.count(k) == 1, "3dmain.cpp has changed: no single place for the dump"
s = s.replace(k, r'''    { static int dn=0; if(getenv("MMD_DUMP") && ++dn>=atoi(getenv("MMD_DUMPN"))){
        static Matrix4 sk[MMD_NB+MMD_NMIX]; Matrix4 id; for(int q=0;q<16;q++) id.set(q,(q%5)==0?1.f:0.f);
        g_rt.write_skin(sk,id); int c=getenv("MMD_DUMPC")?atoi(getenv("MMD_DUMPC")):0,j=dn-atoi(getenv("MMD_DUMPN")); char fn[1000]; if(c) snprintf(fn,1000,"%s_%03d.txt",getenv("MMD_DUMP"),j); else snprintf(fn,1000,"%s",getenv("MMD_DUMP")); FILE*fp=fopen(fn,"w");
        fprintf(fp,"%d %d %d %d\n",(int)MMD_NB,(int)MMD_NMIX,(int)POINTNUM,window_width*1000+window_height);
        for(int q=0;q<16;q++) fprintf(fp,"%.9g ",m.m[q]); fprintf(fp,"\n");
        for(int b=0;b<MMD_NB+MMD_NMIX;b++){ for(int q=0;q<16;q++) fprintf(fp,"%.9g ",sk[b].m[q]); fprintf(fp,"\n"); }
        for(int b=0;b<MMD_NB+MMD_NMIX;b++){ for(int q=0;q<16;q++) fprintf(fp,"%.9g ",boneworld[b].m[q]); fprintf(fp,"\n"); }
        for(int v=0;v<(int)POINTNUM;v++) fprintf(fp,"%d %.9g %.9g %.9g\n",(int)bone_index_p[v],pointvec_p[v].x,pointvec_p[v].y,pointvec_p[v].z);
        fclose(fp); if(j+1>=c) exit(0);} }
''' + k)
open(sys.argv[1], "w").write(s)
P
(cd "$B" && g++ -O2 -std=c++17 -w -DMMD_NEW -DPC_PNG $PC_DEFS -pthread -I . 3dmain.cpp texturepoly.cpp fvector2.cpp fvector3.cpp matrix4.cpp pc_main.cpp -o dump)
for t in "$@"; do
    if [ -n "$COUNT" ]; then
        MMD_START=$t MMD_DUMP="$OUT/s$t" MMD_DUMPN=${WARM:-31} MMD_DUMPC=$COUNT MMD_OUT="$B/png" MMD_EVERY=100000 MMD_FRAMES=$((${WARM:-31} + COUNT + 1)) "$B/dump" > "$B/s$t.log" 2>&1
        echo "$OUT/s${t}_000.txt ..: $(ls "$OUT"/s${t}_*.txt | wc -l) frames"; continue
    fi
    MMD_START=$t MMD_DUMP="$OUT/f$t.txt" MMD_DUMPN=${WARM:-31} MMD_OUT="$B/png" MMD_EVERY=1000 MMD_FRAMES=$((${WARM:-31} + 1)) "$B/dump" > "$B/f$t.log" 2>&1
    echo "$OUT/f$t.txt: $(head -1 "$OUT/f$t.txt")"
done
