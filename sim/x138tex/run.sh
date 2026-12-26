#!/bin/sh
# The 138K texture cache and its bilinear unit, by themselves, random requests
cd "$(dirname "$0")/../.." || exit 1; mkdir -p syn/build
{ grep -l 'module eq_l' src/*.sv | head -1 | xargs sed -n '/^module eq_l/,/^endmodule/p'; sed -n '/^module smb_ram/,/^endmodule/p' syn/x138/dmem_mb.sv; } > syn/build/texm.sv
verilator --binary --timing -j 2 -O3 -Wno-fatal -Wno-lint -Wno-style -DTINYGPU_STATS --top-module tb -Mdir syn/build/texo sim/x138tex/tb.sv syn/build/texm.sv syn/x138/tex_cache_w.sv > syn/build/texo.log 2>&1 || { grep -m9 Error syn/build/texo.log; exit 1; }
syn/build/texo/Vtb | grep -E 'TEX|ERROR' | tail -3
