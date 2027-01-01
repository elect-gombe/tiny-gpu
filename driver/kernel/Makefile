# SPDX-License-Identifier: MIT
# make -C <kernel tree> M=$PWD ARCH=riscv CROSS_COMPILE=... modules      (the tree: 6.8 is what it was written for)
obj-m := tinygpu.o $(if $(CONFIG_SPI_MASTER),tinygpu_sd.o)
tinygpu-y := tinygpu_drv.o tinygpu_job.o
obj-m += tgdma.o
tgdma-y := tinygpu_dma.o tinygpu_rec.o
obj-m += $(if $(CONFIG_MMC),tinygpu_mmc.o)
ccflags-y := -I$(src)/../uapi
