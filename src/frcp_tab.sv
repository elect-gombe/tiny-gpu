`default_nettype none
`timescale 1ns/1ns

// FRCP's 128-entry seed table as a block ROM with registered reads (q one cycle after a), one for two FP
// lanes. With FPIPE = 2 it is read in frcp's extra first stage (TABREG = 1). fp_exec also uses it when the FP lanes have no spare first stage (IREG = 0, FPIPE = 1): the core
// gives the table index a cycle early (from READ), so frcp still takes 2 cycles.
module frcp_tab (
    input  wire clk,
    input  wire [6:0] a,
    output reg  [9:0] q,
    input  wire [6:0] b,           // second port (another lane)
    output reg  [9:0] qb
);
`ifdef TG_GOWIN
    // (Gowin's own synthesis makes two ROMs of a table with two read ports: the primitive is named here)
    wire [15:0] o, ob;
    always @(*) begin q = o[9:0]; qb = ob[9:0]; end
    DPB #(.READ_MODE0(1'b0), .READ_MODE1(1'b0), .WRITE_MODE0(2'b00), .WRITE_MODE1(2'b00), .BIT_WIDTH_0(16), .BIT_WIDTH_1(16),
        .BLK_SEL_0(3'b000), .BLK_SEL_1(3'b000), .RESET_MODE("SYNC"),
        .INIT_RAM_00(256'h03910398039e03a503ac03b203b903c003c703cf03d603dd03e503ec03f403fc),
        .INIT_RAM_01(256'h0336033b03400346034b03500356035b03610367036d03730379037f0385038b),
        .INIT_RAM_02(256'h02eb02ef02f302f802fc03010305030a030f03130318031d03220327032c0331),
        .INIT_RAM_03(256'h02ac02b002b402b702bb02bf02c302c602ca02ce02d202d602da02de02e202e7),
        .INIT_RAM_04(256'h0278027b027e028102840287028a028e029102940298029b029e02a202a502a9),
        .INIT_RAM_05(256'h024a024d0250025202550258025b025d0260026302660269026c026f02720275),
        .INIT_RAM_06(256'h022302260228022a022d022f0231023402360239023b023e0240024302450248),
        .INIT_RAM_07(256'h02010203020502070209020b020d020f0212021402160218021a021d021f0221)) r (
        .DOA(o), .DOB(ob), .DIA(16'd0), .DIB(16'd0), .ADA({3'b000, a, 4'b0011}), .ADB({3'b000, b, 4'b0011}), .WREA(1'b0), .WREB(1'b0),
        .CLKA(clk), .CLKB(clk), .CEA(1'b1), .CEB(1'b1), .OCEA(1'b1), .OCEB(1'b1), .RESETA(1'b0), .RESETB(1'b0), .BLKSELA(3'b000), .BLKSELB(3'b000));
`else
    (* rom_style = "block" *) reg [9:0] tab [0:127];
    initial begin
        tab[0] = 10'd1020;
        tab[1] = 10'd1012;
        tab[2] = 10'd1004;
        tab[3] = 10'd997;
        tab[4] = 10'd989;
        tab[5] = 10'd982;
        tab[6] = 10'd975;
        tab[7] = 10'd967;
        tab[8] = 10'd960;
        tab[9] = 10'd953;
        tab[10] = 10'd946;
        tab[11] = 10'd940;
        tab[12] = 10'd933;
        tab[13] = 10'd926;
        tab[14] = 10'd920;
        tab[15] = 10'd913;
        tab[16] = 10'd907;
        tab[17] = 10'd901;
        tab[18] = 10'd895;
        tab[19] = 10'd889;
        tab[20] = 10'd883;
        tab[21] = 10'd877;
        tab[22] = 10'd871;
        tab[23] = 10'd865;
        tab[24] = 10'd859;
        tab[25] = 10'd854;
        tab[26] = 10'd848;
        tab[27] = 10'd843;
        tab[28] = 10'd838;
        tab[29] = 10'd832;
        tab[30] = 10'd827;
        tab[31] = 10'd822;
        tab[32] = 10'd817;
        tab[33] = 10'd812;
        tab[34] = 10'd807;
        tab[35] = 10'd802;
        tab[36] = 10'd797;
        tab[37] = 10'd792;
        tab[38] = 10'd787;
        tab[39] = 10'd783;
        tab[40] = 10'd778;
        tab[41] = 10'd773;
        tab[42] = 10'd769;
        tab[43] = 10'd764;
        tab[44] = 10'd760;
        tab[45] = 10'd755;
        tab[46] = 10'd751;
        tab[47] = 10'd747;
        tab[48] = 10'd743;
        tab[49] = 10'd738;
        tab[50] = 10'd734;
        tab[51] = 10'd730;
        tab[52] = 10'd726;
        tab[53] = 10'd722;
        tab[54] = 10'd718;
        tab[55] = 10'd714;
        tab[56] = 10'd710;
        tab[57] = 10'd707;
        tab[58] = 10'd703;
        tab[59] = 10'd699;
        tab[60] = 10'd695;
        tab[61] = 10'd692;
        tab[62] = 10'd688;
        tab[63] = 10'd684;
        tab[64] = 10'd681;
        tab[65] = 10'd677;
        tab[66] = 10'd674;
        tab[67] = 10'd670;
        tab[68] = 10'd667;
        tab[69] = 10'd664;
        tab[70] = 10'd660;
        tab[71] = 10'd657;
        tab[72] = 10'd654;
        tab[73] = 10'd650;
        tab[74] = 10'd647;
        tab[75] = 10'd644;
        tab[76] = 10'd641;
        tab[77] = 10'd638;
        tab[78] = 10'd635;
        tab[79] = 10'd632;
        tab[80] = 10'd629;
        tab[81] = 10'd626;
        tab[82] = 10'd623;
        tab[83] = 10'd620;
        tab[84] = 10'd617;
        tab[85] = 10'd614;
        tab[86] = 10'd611;
        tab[87] = 10'd608;
        tab[88] = 10'd605;
        tab[89] = 10'd603;
        tab[90] = 10'd600;
        tab[91] = 10'd597;
        tab[92] = 10'd594;
        tab[93] = 10'd592;
        tab[94] = 10'd589;
        tab[95] = 10'd586;
        tab[96] = 10'd584;
        tab[97] = 10'd581;
        tab[98] = 10'd579;
        tab[99] = 10'd576;
        tab[100] = 10'd574;
        tab[101] = 10'd571;
        tab[102] = 10'd569;
        tab[103] = 10'd566;
        tab[104] = 10'd564;
        tab[105] = 10'd561;
        tab[106] = 10'd559;
        tab[107] = 10'd557;
        tab[108] = 10'd554;
        tab[109] = 10'd552;
        tab[110] = 10'd550;
        tab[111] = 10'd547;
        tab[112] = 10'd545;
        tab[113] = 10'd543;
        tab[114] = 10'd541;
        tab[115] = 10'd538;
        tab[116] = 10'd536;
        tab[117] = 10'd534;
        tab[118] = 10'd532;
        tab[119] = 10'd530;
        tab[120] = 10'd527;
        tab[121] = 10'd525;
        tab[122] = 10'd523;
        tab[123] = 10'd521;
        tab[124] = 10'd519;
        tab[125] = 10'd517;
        tab[126] = 10'd515;
        tab[127] = 10'd513;
    end
    always @(posedge clk) begin q <= tab[a]; qb <= tab[b]; end
`endif
endmodule
