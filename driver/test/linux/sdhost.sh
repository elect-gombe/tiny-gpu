#!/bin/bash
# sdhost.sh KERNEL_SOURCE KERNEL_BUILD IMAGE FIRMWARE ROOT.cpio.xz WORK [ONLY]: the 4-line SD card's driver and the DMA's, both real, with the circuit and the card of fake_sdhost.h, in QEMU with the board's kernel (no atomic
# instructions). Each case a machine of its own, JOBS (4) at the same time, some 2 minutes in all: raw blocks, a partition with ext4 written, taken off and put on again; with wrong CRCs, lost interrupts, silence, errors of the DMA. ONLY: just that case
set -e; SRC=$1 B=$2 IMG=$3 FW=$4 RD=$5 W=$6 ONLY=$7; H=$(cd "$(dirname "$0")" && pwd); D=$(cd "$H/../.." && pwd); rm -rf "$W"; mkdir -p "$W/m/test/linux" "$W/m/kernel" "$W/m/common" "$W/i/mod"
cp "$D"/kernel/tinygpu_dma.[ch] "$D/kernel/tinygpu_mmc.c" "$W/m/kernel/"; cp "$D"/common/tg_dma.[ch] "$W/m/common/"; cp "$H/fake_sdhost.h" "$W/m/test/linux/"; cp "$H/../fake_dma.h" "$W/m/test/"
printf '#define FAKE_FOR_DMA\n#include "fake_sdhost.h"\n' > "$W/m/test/linux/fake_dma_hw.h"; echo '#include "../common/tg_dma.c"' > "$W/m/kernel/rec.c"; printf '#include <linux/module.h>\n#include "../common/tg_dma.h"\n#define FAKE_HW\n#include "../test/linux/fake_sdhost.h"\n' > "$W/m/kernel/fakehw.c"
printf 'obj-m := fakehw.o tgdma.o tinygpu_mmc.o\ntgdma-y := tinygpu_dma.o rec.o\n' > "$W/m/kernel/Makefile"
make -s -C "$SRC" O="$B" M="$W/m/kernel" ARCH=riscv CROSS_COMPILE=riscv64-linux-gnu- KCFLAGS="-D__data_racy= -DDMA_FAKE -DSDHOST_FAKE -DDMA_TOP=0xc0000000u $KCF" KAFLAGS="$KCF" KBUILD_MODPOST_WARN=1 modules 2>&1 | grep -v -E "^$|undefined|Module.symvers|modversions|unresolved|MODPOST_WARN|own risk|dependencies" | sed "s#$W/##g" || true
cp "$W"/m/kernel/{fakehw,tgdma,tinygpu_mmc}.ko "$W/i/mod/"
truncate -s 12M "$W/fs"; mkdir "$W/f"; head -c 3000000 /dev/urandom > "$W/f/big"; echo hello > "$W/f/small"; mke2fs -q -t ext4 -d "$W/f" "$W/fs"
{ truncate -s 1M "$W/disk"; cat "$W/fs" >> "$W/disk"; echo '2048,24576,83' | /usr/sbin/sfdisk -q "$W/disk"; }; cp "$W/disk" "$W/i/disk"; md5sum < "$W/f/big" | cut -d' ' -f1 > "$W/i/sum"; stat -c %s "$W/disk" > "$W/i/size"
cat > "$W/i/t.sh" <<'T'
p=/sys/module/tinygpu_mmc/parameters; f=/sys/module/fakehw/parameters; ok() { [ "$1" = "$2" ] && echo "SD ok: $3" || echo "SD WRONG: $3 ($1, $2)"; }
. /opt; insmod /mod/fakehw.ko $HW; insmod /mod/tgdma.ko; insmod /mod/tinygpu_mmc.ko $DRV; for i in 1 2 3 4 5 6 7 8; do [ -b /dev/mmcblk0 ] && break; sleep 1; done; dmesg | grep -i -E "mmc|sdhost" | head -20
[ -b /dev/mmcblk0 ] || { echo "SD no card"; echo SD end; poweroff -f; }; echo "SD size $(cat /sys/block/mmcblk0/size), $(grep -h -E 'actual|width|timing' /sys/kernel/debug/mmc0/ios | tr -s '\t\n' ' ')"; for x in $LATER; do echo ${x#*=} > $f/${x%=*}; done
n=$(cat /size); dd if=/disk of=/dev/mmcblk0 bs=64k conv=fsync 2>&1 | tail -1; echo 3 > /proc/sys/vm/drop_caches; ok "$(head -c $n /dev/mmcblk0 | md5sum)" "$(md5sum < /disk)" "raw blocks"
cd /sys/bus/platform/drivers/tinygpu-mmc; echo tinygpu-mmc > unbind; echo tinygpu-mmc > bind; cd /; sleep 3; ls /dev/mmcblk0p1; mkdir -p /m
mount -t ext4 /dev/mmcblk0p1 /m; ok "$(md5sum < /m/big | cut -d' ' -f1)" "$(cat /sum)" "file of 3 MB"; ok "$(cat /m/small)" hello "small file"
cp /m/big /m/two; i=0; while [ $i -lt 60 ]; do echo $i > /m/n$i; i=$((i+1)); done; dd if=/dev/zero bs=1 count=777 seek=33333 of=/m/odd 2>/dev/null; umount /m; echo 3 > /proc/sys/vm/drop_caches; mount -t ext4 /dev/mmcblk0p1 /m
ok "$(md5sum < /m/two | cut -d' ' -f1)" "$(cat /sum)" "written file after a new mount"; ok "$(cat /m/n*|wc -l) $(wc -c < /m/odd)" "60 34110" "small files"; umount /m
dd if=/disk of=/dev/mmcblk0 bs=1M count=4 seek=40 oflag=direct 2>/dev/null; dd if=/dev/mmcblk0 of=/x bs=1M count=4 skip=40 iflag=direct 2>/dev/null; ok "$(md5sum < /x)" "$(head -c 4194304 /disk | md5sum)" "without the page cache"
echo "SD bad $(cat $f/bad) $(cat $f/dma_bad), commands $(cat $f/commands), not allowed $(cat $f/illegal), blocks read $(cat $f/reads), written $(cat $f/writes), given up $(cat $f/drops)"; echo "SD driver: lost $(cat $p/lost), wrong CRCs $(cat $p/crcs), tried $(cat $p/tunes) times, slower $(cat $p/slower), given up $(cat $p/given_up), works $(printf %x $(cat $p/works)), setting $(cat $p/timing), CTRL $(printf %x $(cat $f/ctrl))"
echo "SD errors in Linux: $(dmesg | grep -c -E 'I/O error|EXT4-fs err'), oopses $(dmesg | grep -i -c -E 'oops|call trace|BUG|WARNING')"; dmesg | grep -E "fake_|I/O error|EXT4-fs err|WARN|BUG|hang|slower|Call" | head -12; echo SD end; poweroff -f
T
i=0; while IFS='|' read -r name hw drv later; do i=$((i+1)); [ -z "$ONLY" ] || [ "$ONLY" = $i ] || continue; while [ "$(jobs -rp | wc -l)" -ge "${JOBS:-4}" ]; do wait -n || true; done; w="$W/$i"; mkdir -p "$w"; cp -r "$W/i" "$w/i"; echo "== $i $name" > "$w/name"; printf 'HW="%s" DRV="%s" LATER="%s"\n' "$hw" "$drv" "$later" > "$w/i/opt"
(cd "$B" && bash "$SRC/usr/gen_initramfs.sh" -o "$w/x.cpio" -u squash -g squash "$w/i"); cp "$RD" "$w/rd"; truncate -s %4 "$w/rd"; cat "$w/x.cpio" >> "$w/rd"; rm -rf "$w/x.cpio" "$w/i"
timeout ${LIMIT:-95} qemu-system-riscv32 -M virt -cpu rv32,a=false,sstc=off,zawrs=off,zba=off,zbb=off,zbc=off,zbs=off,zicbom=off,zicboz=off -m 640 -smp 1 -nographic -bios "$FW" -kernel "$IMG" -initrd "$w/rd" -append "earlycon=sbi console=ttyS0 rd.do=sh+/t.sh" < /dev/null > "$w/log" 2>&1 &
done <<'C'
all is well|||
no CMD23, 2 ns of way, an interrupt lost now and then|cmd23=0 trip=2 lose=37 twice=5||
wrong CRCs, 8 ns of way, two interrupts for each transfer|trip=8 twice=1||flip=2100 wflip=3100
no answers, no data, long busy||wait_ms=1500|mute=301 dead=170 slow=130
errors of the DMA, hanging starts, giving up does not help now and then||wait_ms=300|derr=70 hang=110 deaf=3
all through pages of our own, everything into the DMA||always_copy=1 by_cpu=0|flip=5000
no DMA in the circuit|marks=2||
an old small card, no high speed|v2=0 hs=0 cmd23=0||
50 MHz never works|best=2||flip=4000
the card is in SPI mode|left=0||
a circuit without all this|marks=0||
a reading from before is under way|left=3||
a reading from before, giving up does not help|left=3 deaf=1||
C
wait || true; for k in $(seq $i); do [ -f "$W/$k/name" ] || continue; cat "$W/$k/name"; tr -d '\r' < "$W/$k/log" | sed -n '/its start/,$p' | grep -a -E "SD |mmc|fake_|error|WARN|BUG|slower|hang|Call|Oops|copied|tinygpu" | grep -a -v -E "Kernel command|EXT4-fs .*(mounted|unmounting)|of [0-9]* records done" | cut -c1-230; done
