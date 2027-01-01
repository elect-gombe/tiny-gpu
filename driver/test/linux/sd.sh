#!/bin/bash
# sd.sh KERNEL_SOURCE KERNEL_BUILD IMAGE FIRMWARE ROOT.cpio.xz WORK [HZ [FLIP]]: the SD driver with the card of fake_sd.h, in QEMU with the board's kernel (no atomic instructions). Raw blocks, a partition, ext4 written,
# taken off, put on again; FLIP: every so many blocks one bit arrives wrong, Linux has to notice and read again
set -e; SRC=$1 B=$2 IMG=$3 FW=$4 RD=$5 W=$6 HZ=${7:-12500000} FLIP=${8:-0}; H=$(cd "$(dirname "$0")" && pwd); D=$(cd "$H/../.." && pwd); rm -rf "$W"; mkdir -p "$W/m/test/linux" "$W/m/kernel" "$W/i/mod"
cp "$D/kernel/tinygpu_sd.c" "$W/m/kernel/"; cp "$H/fake_sd.h" "$W/m/test/linux/"; echo 'obj-m := tinygpu_sd.o' > "$W/m/kernel/Makefile"
make -s -C "$SRC" O="$B" M="$W/m/kernel" ARCH=riscv CROSS_COMPILE=riscv64-linux-gnu- KCFLAGS="-D__data_racy= -DSD_FAKE" modules 2>&1 | grep -v "^$" | sed "s#$W/##g" || true
cp "$W/m/kernel/tinygpu_sd.ko" "$W/i/mod/"; python3 -I "$D/boot/noatomic.py" "$W/i/mod/tinygpu_sd.ko"
truncate -s 24M "$W/fs"; mkdir "$W/f"; head -c 5000000 /dev/urandom > "$W/f/big"; echo hello > "$W/f/small"; mke2fs -q -t ext4 -d "$W/f" "$W/fs"
{ truncate -s 1M "$W/disk"; cat "$W/fs" >> "$W/disk"; echo '2048,49152,83' | /usr/sbin/sfdisk -q "$W/disk"; }; cp "$W/disk" "$W/i/disk"; md5sum < "$W/f/big" | cut -d' ' -f1 > "$W/i/sum"; stat -c %s "$W/disk" > "$W/i/size"
cat > "$W/i/t.sh" <<'T'
f=/sys/kernel/debug/fake_sd; ok() { [ "$1" = "$2" ] && echo "SD ok: $3" || echo "SD WRONG: $3 ($1, $2)"; }
insmod /mod/tinygpu_sd.ko fake_mb=96 fake_hz=HZ fake_bus=BUS; for i in 1 2 3 4 5 6 7 8 9 10; do [ -b /dev/mmcblk0 ] && break; sleep 1; done; dmesg | grep -i -E "mmc|sd"; [ -b /dev/mmcblk0 ] || { echo "SD WRONG: no card"; poweroff -f; }; cat /sys/block/mmcblk0/size
n=$(cat /size); dd if=/disk of=/dev/mmcblk0 bs=64k conv=fsync 2>&1 | tail -1; echo 3 > /proc/sys/vm/drop_caches; ok "$(head -c $n /dev/mmcblk0 | md5sum)" "$(md5sum < /disk)" "raw blocks"
cd /sys/bus/spi/drivers/mmc_spi; d=$(ls -d spi*); echo $d > unbind; echo $d > bind; cd /; sleep 3; ls /dev/mmcblk0p1; mkdir -p /m; echo FLIP > /sys/module/tinygpu_sd/parameters/fake_flip
mount -t ext4 /dev/mmcblk0p1 /m; ok "$(md5sum < /m/big | cut -d' ' -f1)" "$(cat /sum)" "file of 5 MB"; ok "$(cat /m/small)" hello "small file"
cp /m/big /m/two; i=0; while [ $i -lt 60 ]; do echo $i > /m/n$i; i=$((i+1)); done; dd if=/dev/zero bs=1 count=777 seek=33333 of=/m/odd 2>/dev/null; umount /m; echo 3 > /proc/sys/vm/drop_caches; mount -t ext4 /dev/mmcblk0p1 /m
ok "$(md5sum < /m/two | cut -d' ' -f1)" "$(cat /sum)" "written file after a new mount"; ok "$(cat /m/n*|wc -l) $(wc -c < /m/odd)" "60 34110" "small files"; umount /m
echo "SD clock $(cat /sys/module/tinygpu_sd/parameters/fake_clock)"; echo "SD bad $(cat $f/bad), commands $(cat $f/commands), blocks read $(cat $f/reads), written $(cat $f/writes)"; dmesg | grep -i -c -E "I/O error|EXT4-fs err|oops|call trace"; dmesg | grep fake_sd | head; echo SD end; poweroff -f
T
sed -i "s/HZ/$HZ/; s/BUS/${BUS:-0}/; s/echo FLIP/echo $FLIP/" "$W/i/t.sh"; (cd "$B" && bash "$SRC/usr/gen_initramfs.sh" -o "$W/x.cpio" -u squash -g squash "$W/i"); cp "$RD" "$W/rd"; truncate -s %4 "$W/rd"; cat "$W/x.cpio" >> "$W/rd"
timeout 100 qemu-system-riscv32 -M virt -cpu rv32,a=false,sstc=off,zawrs=off,zba=off,zbb=off,zbc=off,zbs=off,zicbom=off,zicboz=off -m 1024 -smp 1 -nographic -bios "$FW" -kernel "$IMG" -initrd "$W/rd" \
  -append "earlycon=sbi console=ttyS0 rd.do=sh+/t.sh" < /dev/null > "$W/log" 2>&1 || true
tr -d '\r' < "$W/log" | sed -n '/its start/,$p' | cut -c1-150
