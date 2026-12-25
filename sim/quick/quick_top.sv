`default_nettype none
`timescale 1ns/1ns

// core_pipe_wide as the band build uses it (3 warps, 4 threads, icache, 2 FP lanes, TEXC,
// shared LSUs, 18-bit data addresses), with packed ports for sim/quick/tb_quick.v
module quick_top #(
    parameter SB = 0, parameter FP_IREG = 1, parameter FP_FPIPE = 2, parameter FMA = 0,
    parameter RF_BRAM_RS = 1, parameter RF_BRAM_RT = 1, parameter FP16 = 1, parameter FPRF = 0, parameter ICFILL = 0
) (
    input wire r_mode,
    input wire clk, input wire reset,
    input wire [2:0] warp_reset, input wire [2:0] start, output wire [2:0] done,
    input wire [23:0] block_id,                 // 8 bits per warp
    output wire p_valid, output wire [9:0] p_addr, input wire p_ready, input wire [31:0] p_data,
    output wire [3:0] d_rv, output wire [71:0] d_ra, input wire [3:0] d_rr, input wire [63:0] d_rd,
    output wire [3:0] d_wv, output wire [71:0] d_wa, output wire [63:0] d_wd, input wire [3:0] d_wr,
    input wire [2:0] pl_we, input wire [4:0] pl_ra, input wire [63:0] pl_d,
    output wire tq_valid, output wire [1:0] tq_w, output wire [4:0] tq_rd, output wire [63:0] tq_a,
    input wire tq_pop, output wire tr_ready, output wire pl_ok, input wire tr_valid, input wire [1:0] tr_w, input wire [4:0] tr_rd, input wire [63:0] tr_d,
    output wire emit_valid, output wire [1:0] emit_w, output wire [63:0] emit_color, output wire [63:0] emit_z,
    output wire [6:0] c_raddr, input wire [31:0] c_q
);
    localparam W = 3, T = 4, NL = 12;
    wire [9:0] rpc [W-1:0];
    wire [7:0] bid [W-1:0];
    wire [2:0] tcnt [W-1:0];
    wire [W-1:0] pv; wire [9:0] pa [W-1:0]; wire [W-1:0] pr; wire [31:0] pd [W-1:0];
    wire [NL-1:0] rv, rr, wv, wr;
    wire [17:0] ra [NL-1:0]; wire [17:0] wa [NL-1:0];
    wire [15:0] rd [NL-1:0]; wire [15:0] wd [NL-1:0];
    wire [15:0] pld [T-1:0]; wire [15:0] pldh [T-1:0];
    wire [15:0] tqa [T-1:0]; wire [15:0] trd [T-1:0];
    wire [15:0] ec [T-1:0]; wire [15:0] ez [T-1:0];
    genvar i;
    for (i = 0; i < W; i = i + 1) begin : wv_
        assign rpc[i] = 10'd0; assign bid[i] = block_id[8*i +: 8]; assign tcnt[i] = 3'd4;
        assign pr[i] = (i == 0) ? p_ready : 1'b0; assign pd[i] = p_data;
    end
    assign p_valid = pv[0]; assign p_addr = pa[0];
    for (i = 0; i < NL; i = i + 1) begin : lv
        if (i < T) begin : u
            assign d_rv[i] = rv[i]; assign d_ra[18*i +: 18] = ra[i]; assign rr[i] = d_rr[i]; assign rd[i] = d_rd[16*i +: 16];
            assign d_wv[i] = wv[i]; assign d_wa[18*i +: 18] = wa[i]; assign d_wd[16*i +: 16] = wd[i]; assign wr[i] = d_wr[i];
        end else begin : n
            assign rr[i] = 1'b0; assign rd[i] = 16'd0; assign wr[i] = 1'b0;
        end
    end
    for (i = 0; i < T; i = i + 1) begin : tv
        assign pld[i] = pl_d[16*i +: 16]; assign pldh[i] = 16'd0;
        assign tq_a[16*i +: 16] = tqa[i]; assign trd[i] = tr_d[16*i +: 16];
        assign emit_color[16*i +: 16] = ec[i]; assign emit_z[16*i +: 16] = ez[i];
    end
    wire [11:0] txa, txb;
    wire [10:0] cra [(T+3)/4-1:0]; wire [31:0] crq [(T+3)/4-1:0]; assign c_raddr = cra[0][6:0]; assign crq[0] = c_q;      // (T = 4: one quad)
    wire unused_pre; wire [1:0] unused_prew;
    core_pipe_wide #(
        .DATA_MEM_ADDR_BITS(18), .DATA_MEM_DATA_BITS(16), .PROGRAM_MEM_ADDR_BITS(10), .PROGRAM_MEM_DATA_BITS(32),
        .THREADS_PER_BLOCK(T), .WARPS(W), .ICACHE(1), .ICACHE_LINES(256), .HAS_DIV(0), .FP_LANES(2), .FP32(1),
        .RASTER(1), .LOGIC(1), .RCP(1), .SHLSU(1), .MSHIFT(1), .TEX_AB(12), .TEXC(1), .CSCALE(0), .FMA(FMA),
        .FP_IREG(FP_IREG), .FP_FPIPE(FP_FPIPE), .RF_BRAM_RS(RF_BRAM_RS), .RF_BRAM_RT(RF_BRAM_RT), .SB(SB), .FP16(FP16), .FPRF(FPRF), .ICFILL(ICFILL)
    ) core (
        .clk(clk), .reset(reset), .r_mode(r_mode), .warp_reset(warp_reset), .reset_pc(rpc), .start(start), .done(done),
        .block_id(bid), .thread_count(tcnt),
        .program_mem_read_valid(pv), .program_mem_read_address(pa), .program_mem_read_ready(pr), .program_mem_read_data(pd),
        .data_mem_read_valid(rv), .data_mem_read_address(ra), .data_mem_read_ready(rr), .data_mem_read_data(rd),
        .data_mem_write_valid(wv), .data_mem_write_address(wa), .data_mem_write_data(wd), .data_mem_write_ready(wr),
        .preload_we(pl_we), .preload_ra(pl_ra), .preload_d(pld), .preload_wide(1'b0), .preload_d_hi(pldh),
        .tex_raddr_a(txa), .tex_raddr_b(txb), .tex_rdata_a(16'd0), .tex_rdata_b(16'd0),
        .tq_valid(tq_valid), .tq_w(tq_w), .tq_rd(tq_rd), .tq_a(tqa), .tq_pop(tq_pop),
        .tr_valid(tr_valid), .tr_w(tr_w), .tr_rd(tr_rd), .tr_d(trd),
        .emit_pre(unused_pre), .emit_pre_w(unused_prew), .emit_valid(emit_valid), .emit_w(emit_w),
        .emit_color(ec), .emit_z(ez), .emit_ok(1'b1), .c_raddr(cra), .c_q(crq), .tr_ready(tr_ready), .preload_ok(pl_ok)
    );
endmodule
