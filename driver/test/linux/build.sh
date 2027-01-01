#!/bin/bash
# build.sh KERNEL_SOURCE KERNEL_BUILD HEADERS OUT: the driver for the fake GPU and for the real one, and the guest's programs. (32-bit RISC-V, Linux 6.8; the kernel's configuration: kernel.config)
set -e -o pipefail; . "$(dirname "$0")/cpu.sh"; cpu "$2" 2; SRC=$1 B=$2 HDR=$3 OUT=$4; H=$(cd "$(dirname "$0")" && pwd); D=$(cd "$H/../.." && pwd); C=riscv64-linux-gnu-; mkdir -p "$OUT/lib/sys"
for v in fake real; do rm -rf "$OUT/$v"; mkdir "$OUT/$v"; cp -r "$D/common" "$D/uapi" "$D/kernel" "$OUT/$v/"; mkdir -p "$OUT/$v/test/linux"; cp "$H"/fake_{gpu,dma_hw}.h "$OUT/$v/test/linux/"; cp "$H/../fake_dma.h" "$OUT/$v/test/"
  make -s -C "$SRC" O="$B" M="$OUT/$v/kernel" ARCH=riscv CROSS_COMPILE=$C KCFLAGS="-D__data_racy= $([ $v = fake ] && echo -DTG_FAKE -DDMA_FAKE -DDMA_TOP=0xc0000000u) $TG_EXTRA" W=1 modules 2>&1 | sed "s#$OUT/##g"; done
for f in stddef.h math.h fcntl.h sys/ioctl.h sys/mman.h; do : > "$OUT/lib/$f"; done; N="$SRC/tools/include/nolibc"
cc() { o=$1; shift; ${C}gcc -march=rv32gc -mabi=ilp32d -std=gnu11 -O2 -ffp-contract=off -fno-stack-protector -static -nostdlib -nostdinc -isystem "$(${C}gcc -print-file-name=include)" -I"$OUT/lib" -I"$N" -I"$HDR/include" -include "$N/nolibc.h" -include "$H/tiny.h" -Wall -Wno-unused-function -Wno-misleading-indentation -o "$OUT/$o" "$@" "$H/div64.c"; }
cc init "$H/init.c"; cc t_drv "$H/t_drv.c"; [ ! -e "$H/t_scene.c" ] || cc t_scene "$H/t_scene.c" "$D/user/tg_draw.c" "$D/user/ws_drm.c"
mkdir -p "$OUT/ram/dev"; cp "$OUT/init" "$OUT/ram/init"; printf 'dir /dev 0755 0 0\nnod /dev/console 0600 0 0 c 5 1\nfile /init %s 0755 0 0\n' "$OUT/init" > "$OUT/list"; "$B/usr/gen_init_cpio" "$OUT/list" > "$OUT/initrd"
# the machine: QEMU's "virt" with the GPU's memory in the middle of its own: 8 MB; 256 MB for a GPU with wide addresses;
# 256 MB for one that does not have them (and must not use more than 8); 256 MB where QEMU puts the first files, so that the kernel can not keep them free (the driver has to refuse that)
machine() { # name, address, bytes, compatible, megabytes of the machine
	qemu-system-riscv32 -M virt,dumpdtb="$OUT/virt.dtb" -cpu $CPU -bios none -m "$5" -smp $SMP_ -nographic > /dev/null 2>&1; "$B/scripts/dtc/dtc" -q -I dtb -O dts "$OUT/virt.dtb" -o "$OUT/virt.dts"
	cat >> "$OUT/virt.dts" <<D
/ { reserved-memory { #address-cells = <2>; #size-cells = <2>; ranges;
      gpu_mem: gpu@$2 { reg = <0 0x$2 0 $3>; no-map; }; gpu_io: io@a1000000 { reg = <0 0xa1000000 0 0x1000>; no-map; }; };
    gpu@a1000000 { compatible = "tinygpu,$4"; reg = <0 0xa1000000 0 0x1000>; memory-region = <&gpu_mem>; }; };
D
	"$B/scripts/dtc/dtc" -q -@ -I dts -O dtb "$OUT/virt.dts" -o "$OUT/$1.dtb"
}
machine gpu 84000000 0x800000 console138k 1024; machine big 90000000 0x10000000 console138k-wide 1024; machine narrow 90000000 0x10000000 console138k 1024; machine overlap 84000000 0x10000000 console138k-wide 1024
ls -la "$OUT"/{fake,real}/kernel/tinygpu.ko "$OUT/t_drv" | awk '{print $5,$9}'
