`default_nettype none
`timescale 1ns/1ns

// BANKED MEMORY CONTROLLER
// > Same ports as controller.sv, but consumer j is always served by channel j % NUM_CHANNELS.
//   Each channel is a one-channel controller over its own NUM_CONSUMERS / NUM_CHANNELS
//   consumers, so the channels don't search all consumers in a chain.
// > In the gpu the data consumers are numbered warp * THREADS + lane, so with 4 lanes and
//   4 channels each lane has its own channel: a warp's 4 loads still go out together.
module controller_banked #(
    parameter ADDR_BITS = 8,
    parameter DATA_BITS = 16,
    parameter NUM_CONSUMERS = 4,
    parameter NUM_CHANNELS = 1,
    parameter WRITE_ENABLE = 1
) (
    input wire clk,
    input wire reset,

    input reg [NUM_CONSUMERS-1:0] consumer_read_valid,
    input reg [ADDR_BITS-1:0] consumer_read_address [NUM_CONSUMERS-1:0],
    output reg [NUM_CONSUMERS-1:0] consumer_read_ready,
    output reg [DATA_BITS-1:0] consumer_read_data [NUM_CONSUMERS-1:0],
    input reg [NUM_CONSUMERS-1:0] consumer_write_valid,
    input reg [ADDR_BITS-1:0] consumer_write_address [NUM_CONSUMERS-1:0],
    input reg [DATA_BITS-1:0] consumer_write_data [NUM_CONSUMERS-1:0],
    output reg [NUM_CONSUMERS-1:0] consumer_write_ready,

    output reg [NUM_CHANNELS-1:0] mem_read_valid,
    output reg [ADDR_BITS-1:0] mem_read_address [NUM_CHANNELS-1:0],
    input reg [NUM_CHANNELS-1:0] mem_read_ready,
    input reg [DATA_BITS-1:0] mem_read_data [NUM_CHANNELS-1:0],
    output reg [NUM_CHANNELS-1:0] mem_write_valid,
    output reg [ADDR_BITS-1:0] mem_write_address [NUM_CHANNELS-1:0],
    output reg [DATA_BITS-1:0] mem_write_data [NUM_CHANNELS-1:0],
    input reg [NUM_CHANNELS-1:0] mem_write_ready
);
    localparam K = NUM_CONSUMERS / NUM_CHANNELS;   // consumers per channel
    genvar c, k;
    generate
        for (c = 0; c < NUM_CHANNELS; c = c + 1) begin : bank
            wire [K-1:0] rv, rr, wv, wr;
            wire [ADDR_BITS-1:0] ra [K-1:0];
            wire [ADDR_BITS-1:0] wa [K-1:0];
            wire [DATA_BITS-1:0] rd [K-1:0];
            wire [DATA_BITS-1:0] wd [K-1:0];
            wire [0:0] m_rv, m_rr, m_wv, m_wr;
            wire [ADDR_BITS-1:0] m_ra [0:0];
            wire [ADDR_BITS-1:0] m_wa [0:0];
            wire [DATA_BITS-1:0] m_rd [0:0];
            wire [DATA_BITS-1:0] m_wd [0:0];
            for (k = 0; k < K; k = k + 1) begin : con
                localparam j = k * NUM_CHANNELS + c;
                assign rv[k] = consumer_read_valid[j];
                assign ra[k] = consumer_read_address[j];
                assign wv[k] = consumer_write_valid[j];
                assign wa[k] = consumer_write_address[j];
                assign wd[k] = consumer_write_data[j];
                assign consumer_read_ready[j] = rr[k];
                assign consumer_read_data[j] = rd[k];
                assign consumer_write_ready[j] = wr[k];
            end
            assign mem_read_valid[c] = m_rv[0];
            assign mem_read_address[c] = m_ra[0];
            assign m_rr[0] = mem_read_ready[c];
            assign m_rd[0] = mem_read_data[c];
            assign mem_write_valid[c] = m_wv[0];
            assign mem_write_address[c] = m_wa[0];
            assign mem_write_data[c] = m_wd[0];
            assign m_wr[0] = mem_write_ready[c];
            controller #(.ADDR_BITS(ADDR_BITS), .DATA_BITS(DATA_BITS), .NUM_CONSUMERS(K),
                         .NUM_CHANNELS(1), .WRITE_ENABLE(WRITE_ENABLE)) ctrl (
                .clk(clk), .reset(reset),
                .consumer_read_valid(rv), .consumer_read_address(ra), .consumer_read_ready(rr),
                .consumer_read_data(rd), .consumer_write_valid(wv), .consumer_write_address(wa),
                .consumer_write_data(wd), .consumer_write_ready(wr),
                .mem_read_valid(m_rv), .mem_read_address(m_ra), .mem_read_ready(m_rr),
                .mem_read_data(m_rd), .mem_write_valid(m_wv), .mem_write_address(m_wa),
                .mem_write_data(m_wd), .mem_write_ready(m_wr));
        end
    endgenerate
endmodule
