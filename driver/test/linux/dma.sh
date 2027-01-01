#!/bin/bash
# dma.sh KERNEL_SOURCE KERNEL_BUILD IMAGE FIRMWARE ROOT.cpio.xz WORK: the DMA's driver with the circuit of fake_dma_hw.h, in QEMU with the board's kernel (no atomic instructions): right, with lost interrupts, with starts
# that hang and are stopped, with errors
set -e; SRC=$1 B=$2 IMG=$3 FW=$4 RD=$5 W=$6; H=$(cd "$(dirname "$0")" && pwd); D=$(cd "$H/../.." && pwd); rm -rf "$W"; mkdir -p "$W/m/test/linux" "$W/m/kernel" "$W/m/common" "$W/i/mod"
cp "$D"/kernel/tinygpu_dma.[ch] "$W/m/kernel/"; cp "$D"/common/tg_dma.[ch] "$W/m/common/"; cp "$H/fake_dma_hw.h" "$W/m/test/linux/"; cp "$H/../fake_dma.h" "$W/m/test/"; printf 'obj-m := tgdma.o\ntgdma-y := tinygpu_dma.o rec.o\n' > "$W/m/kernel/Makefile"; echo '#include "../common/tg_dma.c"' > "$W/m/kernel/rec.c"
make -s -C "$SRC" O="$B" M="$W/m/kernel" ARCH=riscv CROSS_COMPILE=riscv64-linux-gnu- KCFLAGS="-D__data_racy= -DDMA_FAKE -DDMA_TOP=0xc0000000u $KCF" KAFLAGS="$KCF" KBUILD_MODPOST_WARN=1 modules 2>&1 | grep -v -E "^$|undefined|Module.symvers|modversions|unresolved|MODPOST_WARN|own risk|dependencies" | sed "s#$W/##g" || true
cp "$W/m/kernel/tgdma.ko" "$W/i/mod/"
i=0; pids=(); while read -r opt; do i=$((i+1)); w="$W/$i"; mkdir -p "$w"; cp -r "$W/i" "$w/i"		# (each case in a machine of its own, all at the same time)
echo "p=/sys/module/tgdma/parameters; echo '== $opt'; insmod /mod/tgdma.ko $opt; dmesg | grep -E 'tinygpu-dma|fake_dma' | tail -8; echo \"bad \$(cat \$p/fake_bad), lost \$(cat \$p/lost), stopped \$(cat \$p/stops), oopses \$(dmesg | grep -i -c -E 'oops|call trace|BUG')\"; poweroff -f" > "$w/i/t.sh"
(cd "$B" && bash "$SRC/usr/gen_initramfs.sh" -o "$w/x.cpio" -u squash -g squash "$w/i"); cp "$RD" "$w/rd"; truncate -s %4 "$w/rd"; cat "$w/x.cpio" >> "$w/rd"
timeout 70 qemu-system-riscv32 -M virt -cpu rv32,a=false,sstc=off,zawrs=off,zba=off,zbb=off,zbc=off,zbs=off,zicbom=off,zicboz=off -m 1024 -smp 1 -nographic -bios "$FW" -kernel "$IMG" -initrd "$w/rd" -append "earlycon=sbi console=ttyS0 rd.do=sh+/t.sh" < /dev/null > "$w/log" 2>&1 &
pids+=($!); done <<'C'
test=250
test=60 fake_lose=3
test=18 fake_hang=5
test=14 fake_err=4
test=30 fake_no_half=1
test=100 fake_no_split=1
C
wait "${pids[@]}" || true; for k in 1 2 3 4 5 6; do tr -d '\r' < "$W/$k/log" | sed -n '/^== test/,/^bad/p' | cut -c1-190; done
