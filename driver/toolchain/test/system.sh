#!/bin/bash
# system.sh DIR KERNEL_BUILD FIRMWARE: whole systems in QEMU (32-bit RISC-V, one CPU, the board's kernel with CONFIG_RISCV_NOA), half a minute:
# A instructions raise an exception where the CPU has none; pieces with a mark lose nothing, and do without the kernel's help (noa=0: the test is able to notice); lr/sc need no help
set -e; here=$(cd "$(dirname "$0")"; pwd); D=$(cd "$1"; pwd); K=$2 FW=$3; w=$(mktemp -d); trap 'rm -rf "$w"' EXIT; cd "$w"; N=${N:-150000}
"$D/bin/tg-gcc" -O2 -w -static -o raw "$here/raw.c"; "$D/bin/tg-gcc" -O2 -w -static -DN=$N -o mark "$here/stress.c"; "$D/bin/tg-finish" mark > /dev/null; "$D/bin/tg-gcc" -O2 -w --lrsc -DN=$N -o lrsc "$here/stress.c"
for f in raw mark lrsc; do printf 'dir /dev 755 0 0\nnod /dev/console 600 0 0 c 5 1\nfile /init %s/%s 755 0 0\n' "$w" $f > $f.l; "$K/usr/gen_init_cpio" $f.l > $f.cpio; done
vm() { # NAME PROGRAM A NOA
	timeout 60 qemu-system-riscv32 -accel tcg,one-insn-per-tb=on -M virt -cpu rv32,a=$3,sstc=off,zawrs=off,zba=off,zbb=off,zbc=off,zbs=off,zicbom=off,zicboz=off -m 256 -smp 1 -nographic -no-reboot -bios "$FW" \
	  -kernel "$K/arch/riscv/boot/Image" -initrd $2.cpio -append "console=ttyS0 quiet noa=$4" < /dev/null 2>&1 | grep -aE 'RAW|STRESS|anic' | tr -d '\r' > $1.txt || true; }
vm raw raw false 1 & vm mark mark false 1 & vm mark0 mark false 0 & vm lrsc lrsc true 0 & wait; bad=0
ok() { if [ "$2" = "$3" ]; then echo "right: $1"; else echo "WRONG: $1 ($2): $(tr '\n' ' ' < $4)"; bad=1; fi; }
ok "amo, lr and sc raise SIGILL" "$(grep -c 'signal 4' raw.txt)" 3 raw.txt; ok "pieces with a mark, no A in the CPU: nothing lost" "$(grep -c 'STRESS: right' mark.txt)" 1 mark.txt
ok "the same without the kernel's help: things are lost" "$(grep -c 'STRESS: LOST' mark0.txt)" 1 mark0.txt; ok "lr/sc without the kernel's help: nothing lost" "$(grep -c 'STRESS: right' lrsc.txt)" 1 lrsc.txt; exit $bad
