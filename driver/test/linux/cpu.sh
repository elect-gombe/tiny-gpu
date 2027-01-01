# cpu.sh, read by the scripts that start QEMU: cpu KERNEL_BUILD sets CPU, SMP_ and BIOS. A kernel for the board (CONFIG_RISCV_NOA) gets a CPU like the board's: one, and every A instruction raises an
# exception, in the kernel (it stops) and in programs (SIGILL). FW: the firmware without them (driver/boot/fw.*, built for QEMU). Other kernels: QEMU's usual CPU, where A instructions work: nothing is found there
cpu() {
	if grep -q '^CONFIG_RISCV_NOA=y' "$1/.config"; then
		[ -f "$FW" ] || { echo "FW=firmware: OpenSBI itself uses A instructions" >&2; exit 2; }
		CPU=rv32,a=false,sstc=off,zawrs=off,zba=off,zbb=off,zbc=off,zbs=off,zicbom=off,zicboz=off SMP_=1 BIOS=$FW
	else CPU=rv32 SMP_=$2 BIOS=/usr/lib/riscv32-linux-gnu/opensbi/generic/fw_dynamic.bin; echo "($1: a kernel with A instructions; they are not looked for)" >&2; fi
}
