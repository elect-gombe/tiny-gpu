#!/bin/sh
# RVP=1: for rv_pipe.sv: "A.c B.c" linked together for the SDRAM (rvp.ld), up to 2046 words
# FPU=1 (with RVP=1): float instructions (rv_pipe.sv with FPU = 1); include fmath.h for / and sqrtf
# MAXB (bytes, 8184 if not set): the most the program may be; over 16384, crt.S reads the part behind the first 16384 itself
# mk.sh PROGRAM.c OUT.hex [-I dir ..]: a program for rv_min.sv; mk.sh boot.S boot.hex: the loader. GCC: RVCC (default: ESP-IDF's)
set -e
H=$(cd "$(dirname "$0")" && pwd); C=$1; O=$2; shift 2
G=${RVCC:-$(ls "$HOME"/.espressif/tools/riscv32-esp-elf/*/riscv32-esp-elf/bin/riscv32-esp-elf-gcc | tail -1)}; B=${G%gcc}
CXX=; case $C in *.cpp) G=${G%gcc}g++; CXX="-std=gnu++20 -fno-exceptions -fno-rtti -fno-threadsafe-statics -fno-use-cxa-atexit";; esac
rm -f "$O" "$O.bin" "$O.elf"; AR=rv32i; [ "${RVP:-0}" = 0 ] || AR=rv32i_zmmul; L="-T $H/rom.ld $H/crt.S"; A=32; case $C in *boot*.S) L="-Wl,-Ttext=1920"; A=480;; *) [ $AR = rv32i ] || { L="-T $H/rvp.ld $H/crt.S"; A=0; };; esac
ABI=ilp32; [ $AR = rv32i ] || [ "${FPU:-0}" = 0 ] || { AR=rv32if_zmmul; ABI=ilp32f; set -- -mno-fdiv -fno-math-errno "$@"; }
[ $AR = rv32i ] || set -- -DRVP "$@"
[ $AR = rv32i ] || [ "${MAXB:-0}" -le 16384 ] || set -- -DSECOND "$@"
"$G" $CXX -march=$AR -mabi=$ABI ${OPT:--Os} -ffreestanding -nostdlib -nostartfiles -fno-builtin -fno-tree-loop-distribute-patterns -I"$H" "$@" $L -Wl,--build-id=none -Wl,--no-warn-rwx-segments $C -o "$O.elf"
[ $AR != rv32i ] || ! "${B}objdump" -d "$O.elf" | grep -E '	(lb|lbu|lh|lhu|sb|sh|csr[a-z]*|ecall|fence[.i]*)	' || { echo "rv_min has no such instruction"; exit 1; }
[ $AR = rv32i ] || ! "${B}objdump" -d "$O.elf" | grep -qE '	(sb|sh)	' || echo "note: $C has sb or sh: a circuit from before issue 19's fix spoils other bytes (docs/cpu-guide.md)"
[ $AR != rv32if_zmmul ] || ! "${B}objdump" -d "$O.elf" | grep -E '	(fmin|fmax|fdiv|fsqrt|fclass|fr[a-z]*csr|fs[a-z]*csr|csr[a-z]*)(\.s)?	' || { echo "rv_pipe has no such instruction (FMIN, FMAX: no -ffast-math, -ffinite-math-only)"; exit 1; }
! "${B}objdump" -h "$O.elf" | grep -E 'init_array|\.ctors' || { echo "crt.S calls no constructors"; exit 1; }
"${B}objcopy" -O binary "$O.elf" "$O.bin"
python3 - "$O.bin" "$O" $A <<'P'
import os, struct, sys
b = open(sys.argv[1], "rb").read(); b += b"\0" * (-len(b) % 4); A = int(sys.argv[3]); A or (len(b) <= int(os.environ.get('MAXB', 8184)) or sys.exit('too long'), print(len(b) // 4, 'words'), sys.exit())
w = [0] * A + list(struct.unpack(f"<{len(b) // 4}I", b)); assert len(w) <= 512
open(sys.argv[2], "w").write("\n".join(f"{x:08x}" for x in w + [0] * (512 - len(w))) + "\n"); print(f"{len(b) // 4} words of {512 - A if A > 32 else 448}")
P
