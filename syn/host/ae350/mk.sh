#!/bin/sh
# syn/host/ae350/mk.sh PROGRAM.c OUT.hex: a program for the chip's RISC-V (MCU = 2; words for ae350_mem.sv's block RAM)
set -e
H=$(cd "$(dirname "$0")" && pwd); C=$1; O=$2; shift 2
G=${RVCC:-riscv64-elf-gcc}; B=${G%gcc}
CXX=; case $C in *.cpp) G=${B}g++; CXX="-std=gnu++20 -fno-exceptions -fno-rtti -fno-threadsafe-statics -fno-use-cxa-atexit";; esac
"$G" $CXX -march=rv32imac_zicsr -mabi=ilp32 -Os -ffreestanding -nostdlib -nostartfiles -fno-builtin -fno-tree-loop-distribute-patterns -DAE350 -I"$H/../mcu" "$@" -T "$H/ae350.ld" -Wl,--build-id=none "$H/start.S" "$C" -o "$O.elf"
"${B}objcopy" -O binary "$O.elf" "$O.bin"
python3 - "$O.bin" "$O" <<'P'
import os, struct, sys
MOST = int(os.environ.get('MOST', 8192))
b = open(sys.argv[1], "rb").read(); b += b"\0" * (-len(b) % 4); assert len(b) <= MOST, f'{len(b)} bytes: {MOST} at the most (ae350_mem ROM_AW)'
w = struct.unpack(f"<{len(b) // 4}I", b); open(sys.argv[2], "w").write("".join(f"{x:08x}\n" for x in w) + "00000000\n" * (MOST // 4 - len(w))); print(len(b), "bytes of", MOST)
P
