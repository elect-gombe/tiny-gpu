`default_nettype none
// Board-level wrapper used only to get a place-and-route timing estimate.
// Program ROM (4x4 matmul) and a 64-word data RAM live inside, so the design
// needs just clk / button / LED pins. Memories answer at once.
module fpga_top #(
    parameter NUM_CORES = 1,
    parameter WARPS_PER_CORE = 1,
    parameter PIPELINE = 0,
    parameter PCH = 1,
    parameter ICACHE = 0,
    parameter WIDE = 0,
    parameter LIGHT_MEM = 0     // 1: data memory answers with a hash of the address (no storage), for fit / timing only
) (
    input wire clk,
    input wire btn_reset,
    input wire btn_start,
    output wire led_done,
    output wire led_x
);
    localparam DW = WIDE ? 16 : 8;
    localparam PW = WIDE ? 32 : 16;

    function automatic [15:0] rom8(input [7:0] a);
        case (a)
            8'd0: rom8 = 16'h50de;
            8'd1: rom8 = 16'h300f;
            8'd2: rom8 = 16'h9101;
            8'd3: rom8 = 16'h9204;
            8'd4: rom8 = 16'h9300;
            8'd5: rom8 = 16'h9410;
            8'd6: rom8 = 16'h9520;
            8'd7: rom8 = 16'h6602;
            8'd8: rom8 = 16'h5762;
            8'd9: rom8 = 16'h4707;
            8'd10: rom8 = 16'h9800;
            8'd11: rom8 = 16'h9900;
            8'd12: rom8 = 16'h5a62;
            8'd13: rom8 = 16'h3aa9;
            8'd14: rom8 = 16'h3aa3;
            8'd15: rom8 = 16'h7aa0;
            8'd16: rom8 = 16'h5b92;
            8'd17: rom8 = 16'h3bb7;
            8'd18: rom8 = 16'h3bb4;
            8'd19: rom8 = 16'h7bb0;
            8'd20: rom8 = 16'h5cab;
            8'd21: rom8 = 16'h388c;
            8'd22: rom8 = 16'h3991;
            8'd23: rom8 = 16'h2092;
            8'd24: rom8 = 16'h180c;
            8'd25: rom8 = 16'h3950;
            8'd26: rom8 = 16'h8098;
            8'd27: rom8 = 16'hf000;
            default: rom8 = 16'h0000;
        endcase
    endfunction
    function automatic [31:0] rom32(input [7:0] a);
        case (a)
            8'd0: rom32 = 32'h5077c000;
            8'd1: rom32 = 32'h3003e000;
            8'd2: rom32 = 32'h9a000001;
            8'd3: rom32 = 32'h9a800004;
            8'd4: rom32 = 32'h9b000000;
            8'd5: rom32 = 32'h9b800010;
            8'd6: rom32 = 32'h9c000020;
            8'd7: rom32 = 32'h6c82a000;
            8'd8: rom32 = 32'h5d66a000;
            8'd9: rom32 = 32'h4d034000;
            8'd10: rom32 = 32'h9d800000;
            8'd11: rom32 = 32'h9e000000;
            8'd12: rom32 = 32'h5866a000;
            8'd13: rom32 = 32'h38438000;
            8'd14: rom32 = 32'h3842c000;
            8'd15: rom32 = 32'h78400000;
            8'd16: rom32 = 32'h58f2a000;
            8'd17: rom32 = 32'h38c74000;
            8'd18: rom32 = 32'h38c6e000;
            8'd19: rom32 = 32'h78c40000;
            8'd20: rom32 = 32'h59422000;
            8'd21: rom32 = 32'h3dee4000;
            8'd22: rom32 = 32'h3e728000;
            8'd23: rom32 = 32'h2072a000;
            8'd24: rom32 = 32'h1800000c;
            8'd25: rom32 = 32'h39e00000;
            8'd26: rom32 = 32'h804f6000;
            8'd27: rom32 = 32'hf0000000;
            default: rom32 = 32'h0;
        endcase
    endfunction

    wire [PCH-1:0] p_valid;
    wire [7:0] p_addr [PCH-1:0];
    wire [PW-1:0] p_data [PCH-1:0];
    wire [3:0] d_rvalid, d_wvalid;
    wire [7:0] d_raddr [3:0];
    wire [7:0] d_waddr [3:0];
    wire [DW-1:0] d_wdata [3:0];
    wire [DW-1:0] d_rdata [3:0];
    reg [DW-1:0] ram [63:0];
    reg started;

    genvar c;
    generate
        for (c = 0; c < PCH; c = c + 1) begin : pch
            if (WIDE) begin : w
                assign p_data[c] = rom32(p_addr[c]);
            end else begin : n
                assign p_data[c] = rom8(p_addr[c]);
            end
        end
        for (c = 0; c < 4; c = c + 1) begin : dch
            if (LIGHT_MEM) begin : h
                assign d_rdata[c] = {(DW/8){d_raddr[c] ^ 8'h5a}} + c;
            end else begin : r
                assign d_rdata[c] = ram[d_raddr[c][5:0]];
            end
        end
    endgenerate

    reg [DW-1:0] wacc;
    assign led_x = ^wacc;
    always @(posedge clk) begin
        for (int i = 0; i < 4; i = i + 1)
            if (d_wvalid[i]) begin
                if (LIGHT_MEM) wacc <= wacc ^ d_wdata[i] ^ {(DW/8){d_waddr[i]}};
                else ram[d_waddr[i][5:0]] <= d_wdata[i];
            end
        if (btn_reset) started <= 1'b0;
        else if (btn_start) started <= 1'b1;
    end

    gpu #(
        .NUM_CORES(NUM_CORES),
        .WARPS_PER_CORE(WARPS_PER_CORE),
        .PIPELINE(PIPELINE),
        .ICACHE(ICACHE),
        .WIDE(WIDE),
        .DATA_MEM_DATA_BITS(DW),
        .PROGRAM_MEM_DATA_BITS(PW),
        .PROGRAM_MEM_NUM_CHANNELS(PCH)
    ) gpu_instance (
        .clk(clk),
        .reset(btn_reset),
        .start(started),
        .done(led_done),
        .device_control_write_enable(btn_start && !started),
        .device_control_data(8'd16),
        .program_mem_read_valid(p_valid),
        .program_mem_read_address(p_addr),
        .program_mem_read_ready(p_valid),
        .program_mem_read_data(p_data),
        .data_mem_read_valid(d_rvalid),
        .data_mem_read_address(d_raddr),
        .data_mem_read_ready(d_rvalid),
        .data_mem_read_data(d_rdata),
        .data_mem_write_valid(d_wvalid),
        .data_mem_write_address(d_waddr),
        .data_mem_write_data(d_wdata),
        .data_mem_write_ready(d_wvalid)
    );
endmodule
