#!/bin/bash
# sdwho.sh KERNEL_SOURCE KERNEL_BUILD IMAGE FIRMWARE ROOT.cpio.xz WORK DTC: which of the two SD drivers takes the card. The drivers as on the board, with the nodes of boot/board.dts moved to a piece of QEMU's memory that has the words of the
# circuit (the marks, sd_host's CTRL) in it. Nothing answers behind them: only who begins is looked at
set -e; SRC=$1 B=$2 IMG=$3 FW=$4 RD=$5 W=$6 DTC=$7; H=$(cd "$(dirname "$0")" && pwd); D=$(cd "$H/../.." && pwd); rm -rf "$W"; mkdir -p "$W/m/kernel" "$W/m/common" "$W/i/mod"
cp "$D"/kernel/tinygpu_{dma,mmc,sd}.c "$D/kernel/tinygpu_dma.h" "$W/m/kernel/"; sed -i 's/writel\(_relaxed\)\?(v, [th]->word)/(void)v/' "$W"/m/kernel/tinygpu_{dma,mmc}.c; sed -i 's/"tinygpu-sd"/"tinygpu-sdx"/; s/console138k-sd"/console138k-sdx"/' "$W/m/kernel/tinygpu_sd.c"	# (a write would take the marks out of plain memory; the kernel here has an older SPI driver in it)
cp "$D"/common/tg_dma.[ch] "$W/m/common/"; echo '#include "../common/tg_dma.c"' > "$W/m/kernel/rec.c"; printf 'obj-m := tgdma.o tinygpu_mmc.o tinygpu_sd.o\ntgdma-y := tinygpu_dma.o rec.o\n' > "$W/m/kernel/Makefile"
make -s -C "$SRC" O="$B" M="$W/m/kernel" ARCH=riscv CROSS_COMPILE=riscv64-linux-gnu- KCFLAGS="-D__data_racy= -DDMA_TOP=0xc0000000u $KCF" KAFLAGS="$KCF" KBUILD_MODPOST_WARN=1 modules 2>&1 | grep -E "error|warning: [^S]" | grep -v -E "modpost|modversions" || true
cp "$W"/m/kernel/{tgdma,tinygpu_mmc,tinygpu_sd}.ko "$W/i/mod/"
echo 'insmod /mod/$(cat /first).ko; insmod /mod/tgdma.ko; insmod /mod/tinygpu_mmc.ko; insmod /mod/tinygpu_sd.ko; sleep 1; echo WHO: $(ls -d /sys/bus/platform/drivers/tinygpu-mmc/*mmc* /sys/bus/platform/drivers/tinygpu-sdx/*spi* 2>/dev/null); dmesg | grep -E "tinygpu-(mmc|sdx|dma) |oops|BUG"; poweroff -f' > "$W/i/t.sh"
V="qemu-system-riscv32 -M virt -cpu rv32,a=false,sstc=off,zawrs=off,zba=off,zbb=off,zbc=off,zbs=off,zicbom=off,zicboz=off -m 512 -smp 1 -nographic"; $V -bios "$FW" -M dumpdtb="$W/v.dtb" < /dev/null > /dev/null 2>&1 || [ -s "$W/v.dtb" ]; $DTC -q -I dtb -O dts "$W/v.dtb" > "$W/v.dts"
# the page at 0x9f000000 stands for 0xf8000000, 0x9f050000 for sd_host, 0x9f040000 for the DMA
A=0x9f000000; PL=$(sed -n '/plic@c000000/,/};/s/.*phandle = <\(0x[0-9a-f]*\)>.*/\1/p' "$W/v.dts")
# (the last line of the spi node also ends the bus)
nodes() { sed -n '/dma@f8040000/p;/mmc@f8050000/p;/spi@f8000620/,/};/p' "$D/boot/board.dts" | sed 's/f800/9f00/g; s/f804/9f04/g; s/f805/9f05/g; s/console138k-sd"/console138k-sdx"/'; }
nodes > "$W/new"; grep -v 'mmc@' "$W/new" | sed 's/, <0x9f00061c 4>, <0x9f050000 4>//' > "$W/old"
k=0; while IFS='|' read -r name dt marks ctrl first; do k=$((k+1)); w="$W/$k"; mkdir -p "$w"; cp -r "$W/i" "$w/i"; echo "$first" > "$w/i/first"
{ sed '$d' "$W/v.dts" | sed '/^};/,$d'; echo "reserved-memory { #address-cells = <2>; #size-cells = <2>; ranges; regs@9f000000 { reg = <0 $A 0 0x100000>; no-map; }; }; board { #address-cells = <1>; #size-cells = <1>; compatible = \"simple-bus\"; ranges = <0x9f000000 0 0x9f000000 0x100000>; interrupt-parent = <$PL>;"; cat "$W/$dt"; echo "};"; } > "$w/b.dts"; $DTC -q -I dts -O dtb "$w/b.dts" -o "$w/b.dtb"
(cd "$B" && bash "$SRC/usr/gen_initramfs.sh" -o "$w/x.cpio" -u squash -g squash "$w/i"); cp "$RD" "$w/rd"; truncate -s %4 "$w/rd"; cat "$w/x.cpio" >> "$w/rd"
timeout 40 $V -dtb "$w/b.dtb" -bios "$FW" -kernel "$IMG" -initrd "$w/rd" -device loader,addr=$A,data=0x04000000,data-len=4 -device loader,addr=0x9f00061c,data=$marks,data-len=4 -device loader,addr=0x9f050000,data=$ctrl,data-len=4 \
  -append "earlycon=sbi console=ttyS0 rd.do=sh+/t.sh" < /dev/null > "$w/log" 2>&1 || true
echo "== $name"; tr -d '\r' < "$w/log" | grep -a -E "WHO|tinygpu-(mmc|sdx|dma) |oops|BUG" | sort -u | cut -c1-170; done <<'C'
a circuit without sd_host (CTRL's place has something else)|new|0|0xffffffff|tgdma
sd_host, the card answered with 4 lines|new|0x70000|0x4f|tgdma
the same, the SPI driver comes first|new|0x70000|0x4f|tinygpu_sd
sd_host, the card is in SPI mode|new|0x70000|0|tgdma
an older device tree (the firmware left the card in SPI mode)|old|0x70000|0|tgdma
C
