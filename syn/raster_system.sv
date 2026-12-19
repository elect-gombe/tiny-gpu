`default_nettype none
// The raster build without its board pins: gpu with its raster unit, a program ROM holding
// the fragment shader, the texture as BSRAM init data, and a command player that replays the
// host's register writes (triangle setup computed by sim/raster/run_raster.py) after start.
// Used by syn/fpga_raster.sv (timing) and syn/fpga_raster_hdmi.sv (board with HDMI).
module raster_system #(
    parameter WARPS_PER_CORE = 4,
    parameter FP_LANES = 2,
    parameter FP32 = 1,
    parameter HAS_DIV = 1,
    parameter RCP = 1,
    parameter LOGIC = 1,
    parameter DCH = 4,              // data memory channels (compute kernels only)
    parameter BANKED = 1,           // LSU j on channel j % DCH (controller_banked.sv)
    parameter PROG_HEX = "prog.hex",
    parameter CMD_HEX = "cmd.hex",
    parameter TEX_HEX = "tex.hex",
    parameter PROG_WORDS = 32,      // shader ROM depth (LUT ROMs: a shallow one needs no wide muxes,
    parameter CMD_WORDS = 128       // which nextpnr finds hard to place near full)
) (
    input wire clk,
    input wire btn_reset,
    input wire btn_start,
    output wire led_done,
    output wire led_x,
    input wire fb_clk,
    input wire [13:0] fb_a,
    output wire [15:0] fb_d
);
    // program ROM, answers one cycle after the request
    (* ram_style = "logic" *) reg [31:0] prog [0:PROG_WORDS-1];   // small: LUTs (in BSRAM nextpnr reports hold warnings on its address pins)
    initial $readmemh(PROG_HEX, prog);
    wire p_valid; wire [7:0] p_addr [0:0];
    reg p_ready; reg [31:0] p_data;
    wire [31:0] p_data_a [0:0];
    assign p_data_a[0] = p_data;
    always @(posedge clk) begin
        p_ready <= p_valid && !p_ready;
        p_data <= prog[p_addr[0][$clog2(PROG_WORDS)-1:0]];
    end

    // command player: {op[1:0], 1'b0, addr[4:0], data[31:0]}; op 0 write, 1 wait scanner,
    // 2 wait idle, 3 stop
    (* ram_style = "logic" *) reg [39:0] cmd [0:CMD_WORDS-1];   // small: LUTs, leaves BSRAM for shared memory
    initial $readmemh(CMD_HEX, cmd);
    reg [7:0] pc;
    reg [39:0] cw;
    reg running, fetched;
    reg reg_we; reg [4:0] reg_addr; reg [31:0] reg_wdata;
    wire scan_busy, busy;
    // pc points at the next word; a register write takes one cycle, so the triangle
    // registers stream in at one word a cycle (into the raster unit's shadow set)
    always @(posedge clk) begin
        reg_we <= 1'b0;
        if (btn_reset) begin
            running <= 1'b0; pc <= 8'd0; fetched <= 1'b0;
        end else if (!running) begin
            if (btn_start) begin running <= 1'b1; pc <= 8'd0; fetched <= 1'b0; end
        end else if (!fetched) begin
            fetched <= 1'b1; cw <= cmd[pc[$clog2(CMD_WORDS)-1:0]]; pc <= pc + 8'd1;
        end else begin
            case (cw[39:38])
                2'd0: begin reg_we <= 1'b1; reg_addr <= cw[36:32]; reg_wdata <= cw[31:0]; cw <= cmd[pc[$clog2(CMD_WORDS)-1:0]]; pc <= pc + 8'd1; end
                2'd1: if (!scan_busy && !reg_we) begin cw <= cmd[pc[$clog2(CMD_WORDS)-1:0]]; pc <= pc + 8'd1; end
                2'd2: if (!busy && !reg_we) begin cw <= cmd[pc[$clog2(CMD_WORDS)-1:0]]; pc <= pc + 8'd1; end
                default: running <= 1'b0;
            endcase
        end
    end
    assign led_done = !running;

    // compute data memory: a hash of the address (fit / timing only; raster kernels don't use it)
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

    gpu #(
        .NUM_CORES(1), .WARPS_PER_CORE(WARPS_PER_CORE), .PIPELINE(1), .ICACHE(1), .WIDE(1),
        .FP_LANES(FP_LANES), .FP32(FP32), .HAS_DIV(HAS_DIV), .RCP(RCP), .RASTER(1), .LOGIC(LOGIC),
        .ICACHE_LINES(128), .DATA_MEM_DATA_BITS(16), .PROGRAM_MEM_DATA_BITS(32),
        .DATA_MEM_NUM_CHANNELS(DCH), .PROGRAM_MEM_NUM_CHANNELS(1), .TEX_INIT(TEX_HEX), .DATA_MEM_BANKED(BANKED)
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
        .fb_clk(fb_clk), .fb_raddr(fb_a), .fb_rdata(fb_d)
    );
endmodule
