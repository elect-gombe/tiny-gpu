// Port lists of the Gowin primitives used by syn/fpga_raster_hdmi.sv, as black boxes for the
// SystemVerilog front end (read_slang). Synthesis and nextpnr use the real cells.
(* blackbox *)
module rPLL #(parameter FCLKIN = "100", parameter DYN_IDIV_SEL = "false", parameter IDIV_SEL = 0,
    parameter DYN_FBDIV_SEL = "false", parameter FBDIV_SEL = 0, parameter DYN_ODIV_SEL = "false",
    parameter ODIV_SEL = 8, parameter PSDA_SEL = "0000", parameter DYN_DA_EN = "false",
    parameter DUTYDA_SEL = "1000", parameter CLKOUT_FT_DIR = 1'b1, parameter CLKOUTP_FT_DIR = 1'b1,
    parameter CLKOUT_DLY_STEP = 0, parameter CLKOUTP_DLY_STEP = 0, parameter CLKFB_SEL = "internal",
    parameter CLKOUT_BYPASS = "false", parameter CLKOUTP_BYPASS = "false",
    parameter CLKOUTD_BYPASS = "false", parameter DYN_SDIV_SEL = 2, parameter CLKOUTD_SRC = "CLKOUT",
    parameter CLKOUTD3_SRC = "CLKOUT", parameter DEVICE = "GW2A-18") (
    output CLKOUT, output LOCK, output CLKOUTP, output CLKOUTD, output CLKOUTD3,
    input RESET, input RESET_P, input CLKIN, input CLKFB, input [5:0] FBDSEL, input [5:0] IDSEL,
    input [5:0] ODSEL, input [3:0] PSDA, input [3:0] DUTYDA, input [3:0] FDLY);
endmodule
(* blackbox *)
module CLKDIV #(parameter DIV_MODE = "2", parameter GSREN = "false") (
    input HCLKIN, input RESETN, input CALIB, output CLKOUT);
endmodule
(* blackbox *)
module OSER10 #(parameter GSREN = "false", parameter LSREN = "true") (
    output Q, input D0, input D1, input D2, input D3, input D4, input D5, input D6, input D7,
    input D8, input D9, input PCLK, input FCLK, input RESET);
endmodule
(* blackbox *)
module TLVDS_OBUF (input I, output O, output OB);
endmodule
// src/addsub.sv with TG_ADDSUB: syn/tg_map.v turns it into an ALU chain
(* blackbox *)
module tg_addsub #(parameter W = 16) (input [W-1:0] a, input [W-1:0] b, input sub, output [W-1:0] y);
endmodule
