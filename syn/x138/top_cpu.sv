`default_nettype none
// The chip's RISC-V alone (ae350_cpu.sv), with 8 KB of block RAM for the GPU's memory and hello.c's command words: a first test on the board, and small enough
// for Gowin's own placer, which shows where AE350_SOC sits (for place/). SIM: no PLL.
module top_cpu #(parameter CPU_ROM = "", parameter RSTW = 23) (
    input wire clk, output reg uart_tx
`ifdef SIM
    , input wire rst_n, output reg [5:0] led
`endif
);
    // on the board there is no reset pin and no lamps: a port without an IO_LOC would be put on any pin of the chip
`ifndef SIM
    wire rst_n = 1'b1; reg [5:0] led;
`endif
    wire core_clk;
`ifdef SIM
    assign core_clk = clk;
`else
    PLL #(.FCLKIN("50"), .IDIV_SEL(1), .FBDIV_SEL(1), .MDIV_SEL(16), .ODIV1_SEL(1), .CLKOUT1_EN("TRUE")) cpu_pll (
        .CLKIN(clk), .CLKFB(1'b0), .CLKFBOUT(), .LOCK(), .CLKOUT0(), .CLKOUT1(core_clk), .CLKOUT2(), .CLKOUT3(), .CLKOUT4(), .CLKOUT5(), .CLKOUT6(),
        .RESET(1'b0), .PLLPWD(1'b0), .RESET_I(1'b0), .RESET_O(1'b0), .FBDSEL(6'd0), .IDSEL(6'd0), .MDSEL(7'd0), .MDSEL_FRAC(3'd0),
        .ODSEL0(7'd0), .ODSEL0_FRAC(3'd0), .ODSEL1(7'd0), .ODSEL2(7'd0), .ODSEL3(7'd0), .ODSEL4(7'd0), .ODSEL5(7'd0), .ODSEL6(7'd0),
        .DT0(4'd0), .DT1(4'd0), .DT2(4'd0), .DT3(4'd0), .ICPSEL(6'd0), .LPFRES(3'd0), .LPFCAP(2'd0), .PSSEL(3'd0), .PSDIR(1'b0), .PSPULSE(1'b0),
        .ENCLK0(1'b1), .ENCLK1(1'b1), .ENCLK2(1'b1), .ENCLK3(1'b1), .ENCLK4(1'b1), .ENCLK5(1'b1), .ENCLK6(1'b1), .SSCPOL(1'b0), .SSCON(1'b0), .SSCMDSEL(7'd0), .SSCMDSEL_FRAC(3'd0));
`endif
    reg [1:0] rs = 2'b11; always @(posedge clk) rs <= {rs[0], !rst_n};
    wire io_we, io_re, m_req, m_we; wire [9:0] io_a; wire [31:0] io_d, m_wdata; reg [31:0] io_q; wire [20:0] m_addr;
    reg m_ack, m_wr_next, m_rd_valid, m_done; reg [31:0] m_rdata;
    reg [20:0] h_a; reg h_pend;
    reg [1:0] st; reg host, wr; reg [10:0] a; reg [3:0] k; reg wrn_d;
    wire io_ready;
    ae350_cpu #(.CPU_ROM(CPU_ROM), .RSTW(RSTW)) cpu (.clk(clk), .core_clk(core_clk), .reset(rs[1]), .io_we(io_we), .io_re(io_re), .io_a(io_a), .io_d(io_d), .io_q(io_q), .io_ready(io_ready),
        .m_req(m_req), .m_we(m_we), .m_addr(m_addr), .m_ack(m_ack), .m_wr_next(m_wr_next), .m_wdata(m_wdata), .m_rd_valid(m_rd_valid), .m_rdata(m_rdata), .m_done(m_done));
    // the memory: 2 K words; the CPU's bursts, and the command block's (word 128 the word address, 64..71 the words, the eighth starts it)
    (* ram_style = "block" *) reg [31:0] ram [0:2047];
    (* ram_style = "distributed" *) reg [31:0] hbuf [0:7];
    assign io_ready = !h_pend && !(st != 0 && host);
    wire cmd = io_we && io_ready;
    wire [9:0] wa = io_a[9:2];
    wire take = host ? st == 2'd2 : wrn_d;                       // a word of a write arrives
    reg [31:0] hq;
    always @(posedge clk) begin
        if (cmd && wa >= 10'd64 && wa < 10'd72) hbuf[wa[2:0]] <= io_d;
        hq <= hbuf[k[2:0]];
        if (take && wr) ram[a] <= host ? hq : m_wdata;
        else m_rdata <= ram[a];                                  // (this chip has no read-first mode)
        io_q <= 32'd0;                                           // the status: always idle
    end
    always @(posedge clk) begin
        m_ack <= 1'b0; m_wr_next <= 1'b0; m_rd_valid <= 1'b0; m_done <= 1'b0; wrn_d <= m_wr_next;
        if (cmd && wa == 10'd128) h_a <= io_d[20:0];
        if (cmd && wa == 10'd71) h_pend <= 1'b1;
        if (cmd && wa == 10'd132) uart_tx <= io_d[0];
        if (cmd && wa == 10'd133) led <= io_d[5:0];
        case (st)
            2'd0: if (m_req) begin st <= 2'd1; host <= 1'b0; wr <= m_we; a <= {m_addr[20], m_addr[9:0]}; k <= 4'd0; m_ack <= 1'b1; end
                  else if (h_pend) begin st <= 2'd1; host <= 1'b1; wr <= 1'b1; a <= {h_a[20], h_a[9:0]}; k <= 4'd0; h_pend <= 1'b0; end
            2'd1: begin st <= 2'd2; if (!host && wr) m_wr_next <= 1'b1; end        // (the RAM's word, or hbuf's, is out in the next cycle)
            2'd2: begin                                                             // one word every 3 cycles
                if (!host && !wr) m_rd_valid <= 1'b1;
                st <= 2'd3;
            end
            2'd3: begin
                a <= a + 11'd1; k <= k + 4'd1;
                if (k == 4'd7) begin st <= 2'd0; if (!host) m_done <= 1'b1; end else st <= 2'd1;
            end
        endcase
        if (rs[1]) begin st <= 2'd0; h_pend <= 1'b0; uart_tx <= 1'b1; led <= 6'd0; m_ack <= 1'b0; end
    end
endmodule
`default_nettype wire
