// Byte enables of the GW2AR's block RAM (issue 19): block RAMs alone, no CPU. The host sends 512 steps of 8 bytes; they run at full speed, one a cycle, and what three RAMs read is sent back.
// SLOW: 27 MHz, not 63. INV: the RAMs on the other clock edge. KIND: which RAMs d0, d1 are (0: SDPX9B x36, SDPB x32; 1: SPX9 x36, 2 x DPX9B x18; 2: DPB x8, SDPB x8)
// step: [31:0] data, [40:32] write address, [49:41] read address, [53:50] byte enables, [54] CEA, [55] CEB, [56] the parity bits
module top #(parameter SLOW = 0, parameter INV = 0, parameter KIND = 0) (input clk, input uart_rx, output reg uart_tx, output led_n);
  wire c126, c63, lock;
  rPLL #(.FCLKIN("27"), .IDIV_SEL(2), .FBDIV_SEL(13), .ODIV_SEL(8), .DYN_IDIV_SEL("false"), .DYN_FBDIV_SEL("false"), .DYN_ODIV_SEL("false"), .DYN_SDIV_SEL(2),
    .CLKFB_SEL("internal"), .CLKOUT_BYPASS("false"), .PSDA_SEL("0101"), .DUTYDA_SEL("1000"), .CLKOUTP_BYPASS("false"), .CLKOUTD_BYPASS("false"), .DYN_DA_EN("false"),
    .CLKOUTD_SRC("CLKOUT"), .CLKOUTD3_SRC("CLKOUT"), .DEVICE("GW2AR-18C")) pll (.CLKIN(clk), .CLKOUT(c126), .LOCK(lock), .CLKOUTP(), .CLKOUTD(c63), .CLKOUTD3(),
    .RESET(1'b0), .RESET_P(1'b0), .CLKFB(1'b0), .FBDSEL(6'd0), .IDSEL(6'd0), .ODSEL(6'd0), .PSDA(4'd0), .DUTYDA(4'd0), .FDLY(4'd0));
  wire ck; generate if (SLOW) assign ck = clk; else assign ck = c63; endgenerate
  localparam DIV = SLOW ? 234 : 547;
  reg [7:0] r = 0; always @(posedge ck) r <= {r[6:0], lock}; wire rst = !r[7];
  // receive
  reg [2:0] rx; reg [9:0] rc; reg [3:0] rb; reg [7:0] rs; reg rv;
  always @(posedge ck) begin rx <= {rx[1:0], uart_rx}; rv <= 0;
    if (rst) begin rb <= 0; rc <= 0; end
    else if (rb == 0) begin if (!rx[2]) begin rb <= 10; rc <= DIV / 2; end end
    else if (rc != 0) rc <= rc - 1;
    else begin rc <= DIV - 1; rb <= rb - 1; if (rb == 1) rv <= 1; else rs <= {rx[2], rs[7:1]}; end end
  // (10: start, 9..2: data, 1: stop)
  // steps
  reg [11:0] n; reg [31:0] wsh; reg wl, wh; reg [8:0] wad;
  reg run; reg [9:0] pc; reg tx_go;
  (* syn_ramstyle = "block_ram" *) reg [31:0] ml [0:511]; (* syn_ramstyle = "block_ram" *) reg [31:0] mh [0:511];
  reg [31:0] ql, qh; reg [63:0] s;
  wire [31:0] wnx = {rs, wsh[31:8]};
  always @(posedge ck) begin wl <= 0; wh <= 0; run <= run; tx_go <= 0;
    if (rst) begin n <= 0; run <= 0; pc <= 0; end
    else begin
      if (rv) begin wsh <= wnx; n <= n + 1; if (n[1:0] == 3) begin wl <= !n[2]; wh <= n[2]; wad <= n[11:3]; end if (n == 4095) begin run <= 1; pc <= 0; end end
      if (run) begin pc <= pc + 1; if (pc == 600) begin run <= 0; tx_go <= 1; end end
    end
    if (wl) ml[wad] <= wsh; if (wh) mh[wad] <= wsh;
    ql <= ml[pc[8:0]]; qh <= mh[pc[8:0]];
    s <= {qh, ql}; end
  // v1: q holds step pc-1; v2: s holds it; v3: the RAM's DO; v4: c
  reg [9:0] p1, p2, p3, p4; reg v1, v2, v3, v4, v0;
  always @(posedge ck) begin p1 <= pc; v1 <= run && pc < 512; p2 <= p1; v2 <= v1; p3 <= p2; v3 <= v2; p4 <= p3; v4 <= v3; end
  wire [31:0] di = s[31:0]; wire [8:0] wa = s[40:32], ra = s[49:41]; wire [3:0] be = s[53:50]; wire cea = s[54] && v2, ceb = s[55] && v2, par = s[56];
  wire dck; generate if (INV) assign dck = ~ck; else assign dck = ck; endgenerate
  wire [35:0] o0; wire [31:0] o1; wire [35:0] o2;
  wire [35:0] di36 = {par, di[31:24], par, di[23:16], par, di[15:8], par, di[7:0]};
  generate if (KIND == 0) begin : k0
  SDPX9B #(.READ_MODE(1'b0), .BIT_WIDTH_0(36), .BIT_WIDTH_1(36), .BLK_SEL_0(3'b000), .BLK_SEL_1(3'b000), .RESET_MODE("SYNC")) d0 (.DO(o0), .DI(di36), .BLKSELA(3'b000), .BLKSELB(3'b000),
    .ADA({wa, 1'b0, be}), .ADB({ra, 5'b00000}), .CLKA(dck), .CLKB(dck), .CEA(cea), .CEB(ceb), .OCE(1'b1), .RESETA(1'b0), .RESETB(1'b0));
  SDPB #(.READ_MODE(1'b0), .BIT_WIDTH_0(32), .BIT_WIDTH_1(32), .BLK_SEL_0(3'b000), .BLK_SEL_1(3'b000), .RESET_MODE("SYNC")) d1 (.DO(o1), .DI(di), .BLKSELA(3'b000), .BLKSELB(3'b000),
    .ADA({wa, 1'b0, be}), .ADB({ra, 5'b00000}), .CLKA(dck), .CLKB(dck), .CEA(cea), .CEB(ceb), .OCE(1'b1), .RESETA(1'b0), .RESETB(1'b0));
  end else if (KIND == 1) begin : k1
  // a RAM with one port, 36 bits
  SPX9 #(.READ_MODE(1'b0), .WRITE_MODE(2'b00), .BIT_WIDTH(36), .BLK_SEL(3'b000), .RESET_MODE("SYNC")) d0 (.DO(o0), .DI(di36), .BLKSEL(3'b000), .AD({cea ? wa : ra, 1'b0, be}), .CLK(dck), .CE(cea | ceb), .WRE(cea), .OCE(1'b1), .RESET(1'b0));
  // two with two full ports, 18 bits each: A writes, B reads
  wire [35:0] oq; assign o1 = {oq[34:27], oq[25:18], oq[16:9], oq[7:0]};
  genvar f; for (f = 0; f < 2; f = f + 1) begin : e
    DPX9B #(.READ_MODE0(1'b0), .READ_MODE1(1'b0), .WRITE_MODE0(2'b00), .WRITE_MODE1(2'b00), .BIT_WIDTH_0(18), .BIT_WIDTH_1(18), .BLK_SEL_0(3'b000), .BLK_SEL_1(3'b000), .RESET_MODE("SYNC")) d1 (.DOA(), .DOB(oq[18*f +: 18]),
      .DIA(di36[18*f +: 18]), .DIB(18'd0), .BLKSELA(3'b000), .BLKSELB(3'b000), .ADA({1'b0, wa, 2'b00, be[2*f +: 2]}), .ADB({1'b0, ra, 4'b0000}), .CLKA(dck), .CLKB(dck), .CEA(cea), .CEB(ceb), .OCEA(1'b1), .OCEB(1'b1),
      .WREA(1'b1), .WREB(1'b0), .RESETA(1'b0), .RESETB(1'b0));
  end
  end else begin : k2
  DPB #(.READ_MODE0(1'b0), .READ_MODE1(1'b0), .WRITE_MODE0(2'b00), .WRITE_MODE1(2'b00), .BIT_WIDTH_0(8), .BIT_WIDTH_1(8), .BLK_SEL_0(3'b000), .BLK_SEL_1(3'b000), .RESET_MODE("SYNC")) d0 (.DOA(), .DOB(o0[15:0]),
      .DIA({8'd0, di[7:0]}), .DIB(16'd0), .BLKSELA(3'b000), .BLKSELB(3'b000), .ADA({wa, be[1:0], 3'b000}), .ADB({ra, be[3:2], 3'b000}), .CLKA(dck), .CLKB(dck), .CEA(cea), .CEB(ceb), .OCEA(1'b1), .OCEB(1'b1),
      .WREA(1'b1), .WREB(1'b0), .RESETA(1'b0), .RESETB(1'b0));
  assign o0[35:16] = 0;
  SDPB #(.READ_MODE(1'b0), .BIT_WIDTH_0(8), .BIT_WIDTH_1(8), .BLK_SEL_0(3'b000), .BLK_SEL_1(3'b000), .RESET_MODE("SYNC")) d1 (.DO(o1), .DI({24'd0, di[7:0]}), .BLKSELA(3'b000), .BLKSELB(3'b000),
    .ADA({wa, be[1:0], 3'b000}), .ADB({ra, be[3:2], 3'b000}), .CLKA(dck), .CLKB(dck), .CEA(cea), .CEB(ceb), .OCE(1'b1), .RESETA(1'b0), .RESETB(1'b0));
  end endgenerate
  // two halves of 18 bits, each its own RAM
  genvar g; generate for (g = 0; g < 2; g = g + 1) begin : h wire [17:0] x;
    SDPX9B #(.READ_MODE(1'b0), .BIT_WIDTH_0(18), .BIT_WIDTH_1(18), .BLK_SEL_0(3'b000), .BLK_SEL_1(3'b000), .RESET_MODE("SYNC")) d2 (.DO({x, o2[18*g +: 18]}), .DI({18'd0, di36[18*g +: 18]}),
      .BLKSELA(3'b000), .BLKSELB(3'b000), .ADA({1'b0, wa, 2'b00, be[2*g +: 2]}), .ADB({1'b0, ra, 4'b0000}), .CLKA(dck), .CLKB(dck), .CEA(cea), .CEB(ceb), .OCE(1'b1), .RESETA(1'b0), .RESETB(1'b0));
  end endgenerate
  reg [31:0] c0, c1, c2; always @(posedge ck) begin c0 <= {o0[34:27], o0[25:18], o0[16:9], o0[7:0]}; c1 <= o1; c2 <= {o2[34:27], o2[25:18], o2[16:9], o2[7:0]}; end
  (* syn_ramstyle = "block_ram" *) reg [31:0] k0 [0:511]; (* syn_ramstyle = "block_ram" *) reg [31:0] k1 [0:511]; (* syn_ramstyle = "block_ram" *) reg [31:0] k2 [0:511];
  reg [31:0] e0, e1, e2; reg [12:0] t; reg [9:0] tc; reg [3:0] tb; reg [7:0] ts; reg ta;
  always @(posedge ck) begin if (v4) begin k0[p4[8:0]] <= c0; k1[p4[8:0]] <= c1; k2[p4[8:0]] <= c2; end e0 <= k0[t[10:2]]; e1 <= k1[t[10:2]]; e2 <= k2[t[10:2]]; end
  wire [31:0] ex = t[12:11] == 0 ? e0 : t[12:11] == 1 ? e1 : e2;
  always @(posedge ck) begin
    if (rst) begin ta <= 0; uart_tx <= 1; t <= 0; tc <= 0; tb <= 0; end
    else if (tx_go) begin ta <= 1; t <= 0; tb <= 0; tc <= DIV - 1; end
    else if (ta) begin
      if (tc != 0) tc <= tc - 1;
      else begin tc <= DIV - 1; tb <= tb == 10 ? 0 : tb + 1;
        if (tb == 0) begin uart_tx <= 0; ts <= ex[8 * t[1:0] +: 8]; end else if (tb <= 8) begin uart_tx <= ts[0]; ts <= ts >> 1; end else uart_tx <= 1;
        if (tb == 10) begin t <= t + 1; if (t == 6143) ta <= 0; end end end end
  assign led_n = !ta;
endmodule
