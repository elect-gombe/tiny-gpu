`default_nettype none
// Board-level wrapper used only to get a place-and-route timing estimate.
// Program ROM (4x4 matmul) and a 64-byte data RAM live inside, so the design
// needs just clk / button / LED pins. Memories answer at once.
module fpga_top #(
    parameter NUM_CORES = 1,
    parameter WARPS_PER_CORE = 1,
    parameter PIPELINE = 0,
    parameter PCH = 1,
    parameter ICACHE = 0
) (
    input wire clk,
    input wire btn_reset,
    input wire btn_start,
    output wire led_done
);
    function automatic [15:0] rom(input [7:0] a);
        case (a)
            8'd0: rom = 16'h50de;
            8'd1: rom = 16'h300f;
            8'd2: rom = 16'h9101;
            8'd3: rom = 16'h9204;
            8'd4: rom = 16'h9300;
            8'd5: rom = 16'h9410;
            8'd6: rom = 16'h9520;
            8'd7: rom = 16'h6602;
            8'd8: rom = 16'h5762;
            8'd9: rom = 16'h4707;
            8'd10: rom = 16'h9800;
            8'd11: rom = 16'h9900;
            8'd12: rom = 16'h5a62;
            8'd13: rom = 16'h3aa9;
            8'd14: rom = 16'h3aa3;
            8'd15: rom = 16'h7aa0;
            8'd16: rom = 16'h5b92;
            8'd17: rom = 16'h3bb7;
            8'd18: rom = 16'h3bb4;
            8'd19: rom = 16'h7bb0;
            8'd20: rom = 16'h5cab;
            8'd21: rom = 16'h388c;
            8'd22: rom = 16'h3991;
            8'd23: rom = 16'h2092;
            8'd24: rom = 16'h180c;
            8'd25: rom = 16'h3950;
            8'd26: rom = 16'h8098;
            8'd27: rom = 16'hf000;
            default: rom = 16'h0000;
        endcase
    endfunction

    wire [PCH-1:0] p_valid;
    wire [7:0] p_addr [PCH-1:0];
    wire [15:0] p_data [PCH-1:0];
    wire [3:0] d_rvalid, d_wvalid;
    wire [7:0] d_raddr [3:0];
    wire [7:0] d_waddr [3:0];
    wire [7:0] d_wdata [3:0];
    wire [7:0] d_rdata [3:0];
    reg [7:0] ram [63:0];
    reg started;

    genvar c;
    generate
        for (c = 0; c < PCH; c = c + 1) begin : pch
            assign p_data[c] = rom(p_addr[c]);
        end
        for (c = 0; c < 4; c = c + 1) begin : dch
            assign d_rdata[c] = ram[d_raddr[c][5:0]];
        end
    endgenerate

    always @(posedge clk) begin
        for (int i = 0; i < 4; i = i + 1)
            if (d_wvalid[i]) ram[d_waddr[i][5:0]] <= d_wdata[i];
        if (btn_reset) started <= 1'b0;
        else if (btn_start) started <= 1'b1;
    end

    gpu #(
        .NUM_CORES(NUM_CORES),
        .WARPS_PER_CORE(WARPS_PER_CORE),
        .PIPELINE(PIPELINE),
        .ICACHE(ICACHE),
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
