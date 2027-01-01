#!/bin/bash
# DMA='<parameters' or '>parameters': with the shared DMA's driver (on fake_dma_hw.h), loaded before or after the GPU's
# run.sh KERNEL_BUILD OUT NAME "module parameters" "program" ..: starts the test's Linux with them. 0 if all of them were right and the kernel complained of nothing. The log: OUT/NAME/log
. "$(dirname "$0")/cpu.sh"; cpu "$1" 2; B=$1 OUT=$2 NAME=$3 PAR=$4; shift 4; W=$OUT/$NAME; mkdir -p "$W"; rm -f "$W"/{log,args,tinygpu.ko,tgdma.ko,dma}; cp "$OUT/${KO:-fake}/kernel/tinygpu.ko" "$W/" || exit 2; for f in "$OUT"/t_*; do cp "$f" "$W/"; done
[ -z "$DMA" ] || { cp "$OUT/fake/kernel/tgdma.ko" "$W/" && echo "$DMA" > "$W/dma" || exit 2; }
{ echo "$PAR"; printf '%s\n' "$@"; } > "$W/args"
timeout "${T:-75}" qemu-system-riscv32 -M virt -cpu $CPU -m 1024 -smp $SMP_ -nographic -monitor none -dtb "$OUT/${DTB:-gpu}.dtb" -bios "$BIOS" -kernel "$B/arch/riscv/boot/Image" -initrd "$OUT/initrd" -append "console=ttyS0 earlycon=uart8250,mmio,0x10000000 rdinit=/init panic=-1 ${APP}" -no-reboot \
  -fsdev local,id=h,path="$W",security_model=none -device virtio-9p-device,fsdev=h,mount_tag=h < /dev/null > "$W/log" 2>&1
r=$?; bad=$(grep -cE 'WARNING|BUG:|kernel BUG|INFO: (possible|task|suspicious|trying)|Oops|Kernel panic|refcount_t|inconsistent lock|possible (circular|recursive)|Call Trace|unreferenced object|WRONG|: BAD|ODEBUG' "$W/log"); ends=$(grep -c 'ALL OVER' "$W/log"); wrong=$(grep '^EXIT' "$W/log" | grep -vc '^EXIT 0 ')
echo "== $NAME [$PAR]${DMA:+ [DMA $DMA]}: qemu $r, came to the end $ends, complaints $bad, programs that failed $wrong"; grep -E '^(INSMOD|RESULT|memory|tinygpu.*not free|EXIT [^0]|RMMOD|info|copies|screen|30 frames|1000 jobs|[0-9]*000 random)' "$W/log" | tr -d '\r'; [ $bad = 0 ] && [ "$ends" = 1 ] && [ $wrong = 0 ]
