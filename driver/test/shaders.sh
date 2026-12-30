#!/bin/bash
# shaders.sh FOLDER: the test's shaders -> FOLDER/*.tgsh
T=$(cd "$(dirname "$0")/../../tools/shc" && pwd); mkdir -p "$1"; O=$(cd "$1" && pwd); p=()
sh() { python3 "$T/tgsh.py" "$T/shaders/$2.spvasm" "$O/$1.tgsh" "$3" & p+=($!); }
sh vert gles.vert '{"vertex": {0: {"binding":0,"stride":24,"offset":0,"format":"rgb32f"}, 1: {"binding":0,"stride":24,"offset":12,"format":"rg32f"}, 2: {"binding":0,"stride":24,"offset":20,"format":"rgba8"}}}'
sh tex gles_tex.frag '{"draw": [(1,0)]}'; sh tex_b gles_tex.frag '{"blend": True}'
sh near gles_tex.frag '{"draw": [(1,0)], "images": {(1,0): {"filter":"nearest","wrap":"clamp"}}}'
sh tint gles_tint.frag '{"draw": [(1,0)]}'; sh tint_b gles_tint.frag '{"draw": [(1,0)], "blend": True}'
sh col gles_color.frag '{}'; sh col_b gles_color.frag '{"blend": True}'
r=0; for q in "${p[@]}"; do wait "$q" || r=1; done; exit $r
