`default_nettype none
// The small CPU, the flash reader of spi_host.sv and the serial line alone, without the GPU: sends what the board's flash holds (flashdump.c) before anything is written there.
module flashdump #(parameter INIT = "") (
    input wire clk, input wire btn_reset,
    output wire flash_clk, output wire flash_cs_n, output wire flash_mosi, input wire flash_miso,
    output reg uart_tx, input wire uart_rx, output wire led_lock_n
);
    wire c, lock;
    rPLL #(.FCLKIN("27"), .IDIV_SEL(2), .FBDIV_SEL(13), .ODIV_SEL(8), .DYN_IDIV_SEL("false"), .DYN_FBDIV_SEL("false"), .DYN_ODIV_SEL("false"),
        .DYN_SDIV_SEL(2), .CLKFB_SEL("internal"), .CLKOUT_BYPASS("false"), .PSDA_SEL("0000"), .DUTYDA_SEL("1000"), .CLKOUTP_BYPASS("false"), .CLKOUTD_BYPASS("false"),
        .DYN_DA_EN("false"), .CLKOUTD_SRC("CLKOUT"), .CLKOUTD3_SRC("CLKOUT"), .DEVICE("GW2AR-18C")
    ) pll (.CLKIN(clk), .CLKOUT(), .LOCK(lock), .CLKOUTP(), .CLKOUTD(c), .CLKOUTD3(), .RESET(1'b0), .RESET_P(1'b0), .CLKFB(1'b0), .FBDSEL(6'd0), .IDSEL(6'd0), .ODSEL(6'd0),
        .PSDA(4'd0), .DUTYDA(4'd0), .FDLY(4'd0));
    assign led_lock_n = !lock;
    reg [7:0] rc = 8'd0; always @(posedge c or negedge lock) if (!lock) rc <= 8'd0; else if (btn_reset) rc <= 8'd0; else if (!rc[7]) rc <= rc + 8'd1;
    wire reset = !rc[7];
    wire x_we, io_we, io_re, f_busy, run; wire [9:0] io_a; wire [31:0] x_d, f_q; reg [3:0] x_b; reg [1:0] rx_s;
    wire io_ready = x_b == 4'd0 && !f_busy;
    rv_min #(.INIT(INIT)) cpu (.clk(c), .reset(reset || !run), .io_we(io_we), .io_re(io_re), .io_a(io_a), .io_d(x_d), .io_q(io_a[9] ? f_q : {24'd0, rx_s[1], 7'd0}), .io_ready(io_ready));
    assign x_we = io_we && io_ready;
    always @(posedge c) begin
        x_b <= {x_b[2:0], x_we}; rx_s <= {rx_s[0], uart_rx};
        if (reset) uart_tx <= 1'b1; else if (x_we && io_a[9:8] == 2'b10 && io_a[4:2] == 3'd4) uart_tx <= x_d[0];
    end
    spi_host #(.MCU(2)) host (.clk(c), .reset(reset), .sclk(1'b0), .mosi(1'b0), .cs_n(1'b1), .miso(), .status(8'd0), .reg_we(), .reg_addr(), .reg_wdata(), .reg_ready(1'b1), .reg_pend(),
        .wb_we(), .wb_a(), .wb_d(), .rb_a(), .rb_q(32'd0), .m_go(), .m_we(), .m_addr(), .ctl_reset(), .ctl_start(), .dcr_we(), .dcr_d(), .n_ent(), .rec4(),
        .dbase(), .dbase1(), .dbase2(), .dbase3(), .pbase(), .l_req(), .l_addr(), .l_ack(1'b0), .l_we(1'b0), .l_d(32'd0), .l_end(1'b0),
        .f_sck(flash_clk), .f_mosi(flash_mosi), .f_cs_n(flash_cs_n), .f_miso(flash_miso), .f_busy(f_busy), .f_q(f_q), .mcu_run(run), .x_we(x_we), .x_a(io_a[9:2]), .x_d(x_d), .k_done(1'b0), .l_busy());
endmodule
