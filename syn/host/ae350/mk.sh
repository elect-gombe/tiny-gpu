#!/bin/sh
# syn/host/ae350/mk.sh PROGRAM.c OUT.hex: a program for the chip's RISC-V (MCU = 2; words for ae350_mem.sv's block RAM)
set -e
H=$(cd "$(dirname "$0")" && pwd); C=$1; O=$2; shift 2
G=${RVCC:-riscv64-elf-gcc}; B=${G%gcc}
"$G" -march=rv32imac_zicsr -mabi=ilp32 -O2 -ffreestanding -nostdlib -nostartfiles -fno-builtin -fno-tree-loop-distribute-patterns -I"$H/.." "$@" -T "$H/ae350.ld" -Wl,--build-id=none "$H/start.S" "$C" -o "$O.elf"
"${B}objcopy" -O binary "$O.elf" "$O.bin"
python3 - "$O.bin" "$O" <<'P'
import struct, sys
b = open(sys.argv[1], "rb").read(); b += b"\0" * (-len(b) % 4); assert len(b) <= 8192, 'too long'
w = struct.unpack(f"<{len(b) // 4}I", b); open(sys.argv[2], "w").write("".join(f"{x:08x}\n" for x in w) + "00000000\n" * (2048 - len(w))); print(len(w), "words of 2048")
P
