#!/bin/sh
# ddr3ip.sh DIR [EBR|LUT|DSR]: Gowin's DDR3 controller (module ddr3_x) for the Tang Console 138K, put together from the files of the installed IDE and these settings
# (32 bits, 400 MHz, 1:4, CL 6; as in Sipeed's TangMega-138K-example, ddr_memory). EBR: its queues in 16 block RAMs, LUT: in 3,400 LUTs more. (gw_sh's create_ipc finds no IP on the Mac.)
IDE=${GOWIN:-/Applications/GowinIDE-Standard.app/Contents/Resources/Gowin_EDA/IDE}; O=$1; mkdir -p "$O"; D=$IDE/ipcore/DDR3/data/ddr3_1_4code_hs
cp $D/DDR3_TOP.v $D/ddr3_1_4code_hs.v $D/gwmc_local_param.v $O/
printf '`define DDR3_PHY_MC\n`define %s_BASED\n`define ARORA_138K\n' ${2:-EBR} > $O/DDR3_define.v
printf '`define module_name_ddr ddr3_x\n`define getname(oriName,tmodule_name) \\~oriName.tmodule_name \n' > $O/ddr3_name.v
cat > $O/gwmc_param.v <<'T'
parameter DRAM_TYPE = "DDR3";
parameter nCK_PER_CLK = 4;
parameter tCK = 2500;
parameter REG_CTRL = "OFF";
parameter DQ_WIDTH = 32;
parameter DRAM_WIDTH = 16;
parameter ECC = "OFF";
parameter RANK_WIDTH = 1;
parameter BANK_WIDTH = 3;
parameter ROW_WIDTH = 15;
parameter COL_WIDTH = 10;
parameter S_AXI_AWID_WIDTH = 4;
parameter S_AXI_ARID_WIDTH = 4;
parameter Arbitration_Mode = "MODE4";
parameter tRP = 15000;
parameter tRRD = 10000;
parameter tRTP = 7500;
parameter tRCD = 15000;
parameter tRC = 55000;
parameter tRAS = 37500;
parameter tFAW = 40000;
parameter tWTR = 7500;
parameter tCKE = 10000;
parameter tREFI = 7800000;
parameter tRFC = 260000;
parameter tDLLK = 512;
parameter BURST_MODE = "8";
parameter BURST_LEN = 1;
parameter BURST_TYPE = "SEQ";
parameter CL = 6;
parameter CWL = 5;
parameter AL = "0";
parameter SLOT_0_CONFIG = 8'b00000001;
parameter SLOT_1_CONFIG = 8'b00000000;
parameter RTT_NOM = "40";
parameter RTT_WR = "OFF";
parameter USER_REFRESH = "OFF";
parameter ADDR_CMD_MODE = "1T";
parameter OUTPUT_DRV = "LOW";
T
