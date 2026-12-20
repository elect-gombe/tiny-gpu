`default_nettype none
// The band-rendering build without its board pins: gpu (BAND = 1, texture cache), the SDRAM
// controller and the scan-out sharing it, a shader ROM, a texture ROM (tile order, copied to
// SDRAM at start), and the command player replaying the host's register writes.
//   command word {op[1:0], up, addr[4:0], data[31:0]}: op 0 write (up = 1: instead send
//   data words of the texture ROM to TEXDATA), 1 wait until the shadow registers are free,
//   2 wait idle, 3 stop.
// Memory map (SDRAM words): frame 0x000000, records 0x040000, bins 0x0C0000, active lists
// 0x0E0000, texture 0x180000 (all set by the commands).
module band_system #(
    parameter WARPS_PER_CORE = 4,
    parameter FP_LANES = 2,
    parameter FP32 = 1,
    parameter HAS_DIV = 0,
    parameter RCP = 1,
    parameter LOGIC = 1,
    parameter DCH = 4,
    parameter BANKED = 1,
    parameter BHB = 3,
    parameter PP = 1,
    parameter TCTS = 3,
    parameter TCWAYS = 1,
    parameter FB_W = 320,
    parameter FB_H = 240,
    parameter PROG_HEX = "prog.hex",
    parameter CMD_HEX = "cmd.hex",
    parameter TEX_HEX = "tex.hex",
    parameter TEX_WORDS = 2048,
    parameter PROG_WORDS = 32,
    parameter CMD_WORDS = 256,
    parameter SD_INIT = 13000,
    parameter SD2X = 1,             // 1: SDRAM on clk2 (2 x clk, aligned) through sdram_2x.sv
    parameter TCFW = SD2X ? 2 : 1
) (
    input wire clk,
    input wire clk2,
    input wire btn_reset,
    input wire btn_start,
    output wire led_done,
    output wire led_x,
    // video side
    input wire pclk,
    input wire preset,
    input wire [9:0] fb_x,
    input wire [9:0] fb_y,
    input wire row_start,
    input wire frame_start,
    output wire [15:0] fb_d,
    // SDRAM pins
    output wire sd_cke, output wire sd_cs_n, output wire sd_ras_n, output wire sd_cas_n, output wire sd_we_n,
    output wire [10:0] sd_addr, output wire [1:0] sd_ba, output wire [3:0] sd_dqm,
    output wire [31:0] sd_dq_out, output wire sd_dq_oe, input wire [31:0] sd_dq_in
);
    // program ROM, answers one cycle after the request
    (* ram_style = "logic" *) reg [31:0] prog [0:PROG_WORDS-1];
    initial $readmemh(PROG_HEX, prog);
    wire p_valid; wire [7:0] p_addr [0:0];
    reg p_ready; reg [31:0] p_data;
    wire [31:0] p_data_a [0:0];
    assign p_data_a[0] = p_data;
    always @(posedge clk) begin
        p_ready <= p_valid && !p_ready;
        p_data <= prog[p_addr[0][$clog2(PROG_WORDS)-1:0]];
    end

    // texture ROM (BSRAM): two texels a word, in the cache's tile order
    reg [31:0] texrom [0:TEX_WORDS-1];
    initial $readmemh(TEX_HEX, texrom);
    reg [$clog2(TEX_WORDS):0] tx_i;
    reg [31:0] tx_q;

    // command player
    (* ram_style = "logic" *) reg [39:0] cmd [0:CMD_WORDS-1];
    initial $readmemh(CMD_HEX, cmd);
    reg [8:0] pc;
    reg [39:0] cw;
    reg running, fetched, uploading, tx_v;
    reg reg_we; reg [4:0] reg_addr; reg [31:0] reg_wdata;
    wire scan_busy, busy, reg_ready;
    always @(posedge clk) tx_q <= texrom[tx_i[$clog2(TEX_WORDS)-1:0]];
    always @(posedge clk) begin
        reg_we <= 1'b0;
        if (btn_reset) begin
            running <= 1'b0; pc <= 9'd0; fetched <= 1'b0; uploading <= 1'b0; tx_v <= 1'b0;
        end else if (!running) begin
            if (btn_start) begin running <= 1'b1; pc <= 9'd0; fetched <= 1'b0; end
        end else if (!fetched) begin
            fetched <= 1'b1; cw <= cmd[pc[$clog2(CMD_WORDS)-1:0]]; pc <= pc + 9'd1;
        end else if (uploading) begin
            // one texture word a cycle while the raster unit takes them; tx_q is the ROM word
            // at tx_i - 1 (tx_v: valid)
            tx_v <= 1'b1;
            if (tx_v && reg_ready && !reg_we) begin
                reg_we <= 1'b1; reg_addr <= 5'd22; reg_wdata <= tx_q;
                tx_i <= tx_i + 1'b1; tx_v <= 1'b0;
                if (tx_i == cw[$clog2(TEX_WORDS):0] - 1) begin
                    uploading <= 1'b0; cw <= cmd[pc[$clog2(CMD_WORDS)-1:0]]; pc <= pc + 9'd1;
                end
            end
        end else begin
            case (cw[39:38])
                2'd0: if (reg_ready) begin
                    if (cw[37]) begin uploading <= 1'b1; tx_i <= 0; tx_v <= 1'b0; end
                    else begin
                        reg_we <= 1'b1; reg_addr <= cw[36:32]; reg_wdata <= cw[31:0];
                        cw <= cmd[pc[$clog2(CMD_WORDS)-1:0]]; pc <= pc + 9'd1;
                    end
                end
                2'd1: if (!scan_busy && !reg_we) begin cw <= cmd[pc[$clog2(CMD_WORDS)-1:0]]; pc <= pc + 9'd1; end
                2'd2: if (!busy && !reg_we) begin cw <= cmd[pc[$clog2(CMD_WORDS)-1:0]]; pc <= pc + 9'd1; end
                default: running <= 1'b0;
            endcase
        end
    end
    assign led_done = !running;

    // compute data memory: a hash of the address (fit / timing only)
    wire [DCH-1:0] d_rvalid, d_wvalid;
    wire [7:0] d_raddr [DCH-1:0];
    wire [7:0] d_waddr [DCH-1:0];
    wire [15:0] d_wdata [DCH-1:0];
    wire [15:0] d_rdata [DCH-1:0];
    reg [15:0] wacc;
    genvar c;
    for (c = 0; c < DCH; c = c + 1) begin : dch
        assign d_rdata[c] = {2{d_raddr[c] ^ 8'h5a}} + c;
    end
    always @(posedge clk)
        for (int i = 0; i < DCH; i = i + 1)
            if (d_wvalid[i]) wacc <= wacc ^ d_wdata[i] ^ {2{d_waddr[i]}};
    assign led_x = ^wacc;

    // SDRAM: scan-out first, then the GPU
    wire [1:0] s_req, s_we, s_ack, s_wr_next, s_rd_valid, s_done;
    wire [20:0] s_addr [1:0];
    wire [5:0] s_nb [1:0];
    wire [31:0] s_wdata [1:0];
    wire m_req, m_we, m_ack, m_wr_next, m_rd_valid, m_done;
    wire [20:0] m_addr; wire [5:0] m_nb; wire [31:0] m_wdata, m_rdata;
    wire g_wide, m_wide; wire [31:0] m_rdata2;
    sd_arb #(.N(2)) arb (.clk(clk), .reset(btn_reset), .c_req(s_req), .c_we(s_we), .c_wide({g_wide, 1'b0}), .m_wide(m_wide), .c_addr(s_addr), .c_nb(s_nb),
        .c_wdata(s_wdata), .c_ack(s_ack), .c_wr_next(s_wr_next), .c_rd_valid(s_rd_valid), .c_done(s_done),
        .m_req(m_req), .m_we(m_we), .m_addr(m_addr), .m_nb(m_nb), .m_wdata(m_wdata), .m_ack(m_ack),
        .m_wr_next(m_wr_next), .m_rd_valid(m_rd_valid), .m_done(m_done));
    if (SD2X) begin : x2
        sdram_2x #(.INIT_CYC(2 * SD_INIT)) sdc (.clk(clk), .clk2(clk2), .reset(btn_reset), .req(m_req), .we(m_we), .wide(m_wide), .addr(m_addr), .nb(m_nb),
            .ack(m_ack), .wr_next(m_wr_next), .wdata(m_wdata), .rd_valid(m_rd_valid), .rdata(m_rdata), .rdata2(m_rdata2), .done(m_done), .ready(),
            .sd_cke(sd_cke), .sd_cs_n(sd_cs_n), .sd_ras_n(sd_ras_n), .sd_cas_n(sd_cas_n), .sd_we_n(sd_we_n),
            .sd_addr(sd_addr), .sd_ba(sd_ba), .sd_dqm(sd_dqm), .sd_dq_out(sd_dq_out), .sd_dq_oe(sd_dq_oe), .sd_dq_in(sd_dq_in));
    end else begin : x1
        sdram_ctrl #(.INIT_CYC(SD_INIT)) sdc (.clk(clk), .reset(btn_reset), .req(m_req), .we(m_we), .addr(m_addr), .nb(m_nb),
            .ack(m_ack), .wr_next(m_wr_next), .wdata(m_wdata), .rd_valid(m_rd_valid), .rdata(m_rdata), .done(m_done), .ready(), .go_burst(1'b1), .wr_take(),
            .sd_cke(sd_cke), .sd_cs_n(sd_cs_n), .sd_ras_n(sd_ras_n), .sd_cas_n(sd_cas_n), .sd_we_n(sd_we_n),
            .sd_addr(sd_addr), .sd_ba(sd_ba), .sd_dqm(sd_dqm), .sd_dq_out(sd_dq_out), .sd_dq_oe(sd_dq_oe), .sd_dq_in(sd_dq_in));
        assign m_rdata2 = 32'd0;
    end
    wire sc_req;
    assign s_req[0] = sc_req;
    assign s_wdata[0] = 32'd0;
    fb_scan #(.FB_W(FB_W), .FB_H(FB_H)) scan (.clk(clk), .reset(btn_reset), .base(21'd0),
        .m_req(sc_req), .m_we(s_we[0]), .m_addr(s_addr[0]), .m_nb(s_nb[0]), .m_ack(s_ack[0]),
        .m_rd_valid(s_rd_valid[0]), .m_rdata(m_rdata), .m_done(s_done[0]),
        .pclk(pclk), .preset(preset), .fb_x(fb_x), .fb_y(fb_y), .row_start(row_start),
        .frame_start(frame_start), .fb_rdata(fb_d));

    gpu #(
        .NUM_CORES(1), .WARPS_PER_CORE(WARPS_PER_CORE), .PIPELINE(1), .ICACHE(1), .WIDE(1),
        .FP_LANES(FP_LANES), .FP32(FP32), .HAS_DIV(HAS_DIV), .RCP(RCP), .RASTER(1), .LOGIC(LOGIC),
        .ICACHE_LINES(128), .DATA_MEM_DATA_BITS(16), .PROGRAM_MEM_DATA_BITS(32),
        .DATA_MEM_NUM_CHANNELS(DCH), .PROGRAM_MEM_NUM_CHANNELS(1), .DATA_MEM_BANKED(BANKED),
        .TEXC(1), .BAND(1), .BHB(BHB), .PP(PP), .TCTS(TCTS), .TCWAYS(TCWAYS), .TCFW(TCFW), .FB_W(FB_W), .FB_H(FB_H)
    ) gpu_instance (
        .clk(clk), .reset(btn_reset), .start(1'b0), .done(),
        .device_control_write_enable(1'b0), .device_control_data(8'd0),
        .program_mem_read_valid(p_valid), .program_mem_read_address(p_addr),
        .program_mem_read_ready(p_ready), .program_mem_read_data(p_data_a),
        .data_mem_read_valid(d_rvalid), .data_mem_read_address(d_raddr),
        .data_mem_read_ready(d_rvalid), .data_mem_read_data(d_rdata),
        .data_mem_write_valid(d_wvalid), .data_mem_write_address(d_waddr),
        .data_mem_write_data(d_wdata), .data_mem_write_ready(d_wvalid),
        .reg_we(reg_we), .reg_addr(reg_addr), .reg_wdata(reg_wdata),
        .raster_scan_busy(scan_busy), .raster_busy(busy),
        .fb_clk(clk), .fb_raddr('0), .fb_rdata(), .reg_ready(reg_ready),
        .gfx_req(s_req[1]), .gfx_we(s_we[1]), .gfx_wide(g_wide), .gfx_rdata2(m_rdata2), .gfx_addr(s_addr[1]), .gfx_nb(s_nb[1]), .gfx_ack(s_ack[1]),
        .gfx_wr_next(s_wr_next[1]), .gfx_wdata(s_wdata[1]), .gfx_rd_valid(s_rd_valid[1]), .gfx_rdata(m_rdata),
        .gfx_done(s_done[1])
    );
endmodule
