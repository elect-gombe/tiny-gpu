# SPDX-License-Identifier: MIT
# make -C <kernel tree> M=$PWD ARCH=riscv CROSS_COMPILE=... modules      (the tree: 6.8 is what it was written for)
obj-m := tinygpu.o
tinygpu-y := tinygpu_drv.o tinygpu_job.o
ccflags-y := -I$(src)/../uapi
