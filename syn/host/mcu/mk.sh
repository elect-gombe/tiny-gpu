#!/bin/sh
# mk.sh PROGRAM.c OUT.hex [-I dir ..]: a program for rv_min.sv. GCC: RVCC (default: ESP-IDF's)
set -e
H=$(cd "$(dirname "$0")" && pwd); C=$1; O=$2; shift 2
G=${RVCC:-$(ls "$HOME"/.espressif/tools/riscv32-esp-elf/*/riscv32-esp-elf/bin/riscv32-esp-elf-gcc | tail -1)}; B=${G%gcc}
"$G" -march=rv32i -mabi=ilp32 -Os -ffreestanding -nostdlib -nostartfiles -fno-builtin -fno-tree-loop-distribute-patterns -I"$H" "$@" -T "$H/rom.ld" -Wl,--build-id=none -Wl,--no-warn-rwx-segments "$H/crt.S" "$C" -o "$O.elf"
! "${B}objdump" -d "$O.elf" | grep -E '	(lb|lbu|lh|lhu|sb|sh|csr[a-z]*|ecall|fence[.i]*)	' || { echo "rv_min has no such instruction"; exit 1; }
"${B}objcopy" -O binary "$O.elf" "$O.bin"
python3 - "$O.bin" "$O" <<'P'
import struct, sys
b = open(sys.argv[1], "rb").read(); b += b"\0" * (-len(b) % 4); w = [0] * 32 + list(struct.unpack(f"<{len(b) // 4}I", b)); assert len(w) <= 512
open(sys.argv[2], "w").write("\n".join(f"{x:08x}" for x in w + [0] * (512 - len(w))) + "\n"); print(f"{len(b) // 4} words of 480")
P
