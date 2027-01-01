#!/bin/bash
# run.sh KERNEL_BUILD DTB DISK WORK [more of the kernel's command line]: the guest (32-bit RISC-V, softmmu), its GPU outside it (gpu.cpp) and its screen at http://127.0.0.1:$PORT (8138) (view.py). Ends when the guest does. SIM: the simulated circuit, for the check in the page.
. "$(dirname "$0")/../test/linux/cpu.sh"; cpu "$1" "${CPUS:-6}"; B=$1 DTB=$2 DISK=$3 W=$4 H=$(cd "$(dirname "$0")" && pwd); APP=$5; mkdir -p "$W/share" "$W/keep"; RAM=/dev/shm/tinygpu-ram-${PORT:=8138}; rm -f $RAM "$W/qmp"; truncate -s 1G $RAM
[ "$W/gpu" -nt "$H/gpu.cpp" ] && [ "$W/gpu" -nt "$H/../model/tg_model.cpp" ] || g++ -O3 -march=native -std=c++20 -Wall -pthread -o "$W/gpu" "$H/gpu.cpp" "$H/../model/tg_model.cpp" || exit
GPU_DUMP=${KEEP:-$W/keep} "$W/gpu" $RAM > "$W/gpu.log" 2>&1 & g=$!; python3 -I "$H/view.py" $RAM "$W/qmp" $PORT $SIM > "$W/view.log" 2>&1 & v=$!; trap 'kill $g $v; rm -f '$RAM EXIT
qemu-system-riscv32 -M virt,memory-backend=m -cpu $CPU -m 1024 -object memory-backend-file,id=m,size=1G,mem-path=$RAM,share=on -smp $SMP_ -accel tcg,thread=multi,tb-size=512 -display none -serial "file:$W/serial.log" -monitor none -qmp "unix:$W/qmp,server,nowait" \
  -dtb "$DTB" -bios "$BIOS" -kernel "$B/arch/riscv/boot/Image" -append "console=ttyS0 root=/dev/vda rw $APP" -no-reboot \
  -drive file="$DISK",format=raw,if=none,id=d -device virtio-blk-device,drive=d -device virtio-rng-device -global virtio-mmio.force-legacy=false -device virtio-tablet-device -device virtio-keyboard-device -fsdev local,id=h,path="$W/share",security_model=none -device virtio-9p-device,fsdev=h,mount_tag=h &
q=$!; echo $q > "$W/pid"; wait $q
