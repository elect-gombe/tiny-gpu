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
    parameter LIGHT_MEM = 0,    // 1: data memory answers with a hash of the address (no storage), for fit / timing only
    parameter FP_LANES = 0,     // with WIDE: FP lanes; the ROM then holds the FP test kernel of sim/fp/run_fp.py
    parameter FP32 = 1,
    parameter HAS_DIV = 1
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

    function automatic [31:0] romfp(input [7:0] a);
        case (a)
            8'd0: romfp = 32'h5077c000;
            8'd1: romfp = 32'h3003e000;
            8'd2: romfp = 32'h90800000;
            8'd3: romfp = 32'h31840000;
            8'd4: romfp = 32'h720c0000;
            8'd5: romfp = 32'h90800010;
            8'd6: romfp = 32'h31840000;
            8'd7: romfp = 32'h728c0000;
            8'd8: romfp = 32'hc310a000;
            8'd9: romfp = 32'ha3188000;
            8'd10: romfp = 32'hb398a000;
            8'd11: romfp = 32'h90800020;
            8'd12: romfp = 32'h31840000;
            8'd13: romfp = 32'h800cc000;
            8'd14: romfp = 32'h90800030;
            8'd15: romfp = 32'h31840000;
            8'd16: romfp = 32'h800ce000;
            8'd17: romfp = 32'he4180400;
            8'd18: romfp = 32'h90800040;
            8'd19: romfp = 32'h31840000;
            8'd20: romfp = 32'h800d0000;
            8'd21: romfp = 32'he4800000;
            8'd22: romfp = 32'hc4a48000;
            8'd23: romfp = 32'h90800050;
            8'd24: romfp = 32'h31840000;
            8'd25: romfp = 32'h800d2000;
            8'd26: romfp = 32'he5180800;
            8'd27: romfp = 32'h90800080;
            8'd28: romfp = 32'h31840000;
            8'd29: romfp = 32'h720c0000;
            8'd30: romfp = 32'h90800090;
            8'd31: romfp = 32'h31840000;
            8'd32: romfp = 32'h728c0000;
            8'd33: romfp = 32'hc3289000;
            8'd34: romfp = 32'ha3195000;
            8'd35: romfp = 32'hb4189000;
            8'd36: romfp = 32'h908000a0;
            8'd37: romfp = 32'h31840000;
            8'd38: romfp = 32'h800cc000;
            8'd39: romfp = 32'h908000b0;
            8'd40: romfp = 32'h31840000;
            8'd41: romfp = 32'h800ce000;
            8'd42: romfp = 32'h908000c0;
            8'd43: romfp = 32'h31840000;
            8'd44: romfp = 32'h800d0000;
            8'd45: romfp = 32'h908000d0;
            8'd46: romfp = 32'h31840000;
            8'd47: romfp = 32'h800d2000;
            8'd48: romfp = 32'he5181800;
            8'd49: romfp = 32'h908000e0;
            8'd50: romfp = 32'h31840000;
            8'd51: romfp = 32'h800d4000;
            8'd52: romfp = 32'h95800007;
            8'd53: romfp = 32'hd0189000;
            8'd54: romfp = 32'h1c000038;
            8'd55: romfp = 32'h95800009;
            8'd56: romfp = 32'h908000f0;
            8'd57: romfp = 32'h31840000;
            8'd58: romfp = 32'h800d6000;
            8'd59: romfp = 32'hf0000000;
            default: romfp = 32'h00000000;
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
                assign p_data[c] = (FP_LANES > 0) ? romfp(p_addr[c]) : rom32(p_addr[c]);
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
        .FP_LANES(FP_LANES),
        .FP32(FP32),
        .HAS_DIV(HAS_DIV),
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
