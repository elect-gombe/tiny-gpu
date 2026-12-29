`default_nettype none
`timescale 1ns/1ns

// FRAME SCAN-OUT FROM SDRAM: feeds video_dvi from a frame in SDRAM (band rendering).
// > Two line buffers in one BSRAM (written on the GPU clock, read on the pixel clock). While
//   the video shows row r from one of them, row r + 1 is read from SDRAM (FB_W / 2 words,
//   one request of FB_W / 16 bursts at base + row * 256) into the other. Row 0 is read during
//   the vertical blanking.
// > The pixel side asks by toggling a flag (row number held with it); the GPU side sees the
//   toggle two flops later.
module fb_scan #(
    parameter FB_W = 320,
    parameter FB_H = 240
) (
    input wire clk,                    // GPU / SDRAM clock
    input wire reset,
    input wire [20:0] base,            // SDRAM word address of the frame, taken when row 0 is read (in the vertical blanking)
    output reg [20:0] shown,           // the one on the screen
    output reg field,                  // changes with every frame of the screen, when base is taken
    // SDRAM client port
    output reg m_req,
    output wire m_we,
    output wire [20:0] m_addr,
    output wire [5:0] m_nb,
    input wire m_ack,
    input wire m_rd_valid,
    input wire [31:0] m_rdata,
    input wire m_done,

    input wire pclk,                   // pixel clock
    input wire preset,
    input wire [9:0] fb_x,             // from video_dvi
    input wire [9:0] fb_y,
    input wire row_start,
    input wire frame_start,
    output wire [15:0] fb_rdata        // a cycle after fb_x / fb_y
);
    localparam WPL = FB_W / 2;         // words a line
    // line buffers: {half, word}
    reg [31:0] lb [0:511];
    reg [8:0] lb_wa;
    reg [31:0] lb_q;
    reg sel;
    always @(posedge clk) if (m_rd_valid) lb[lb_wa] <= m_rdata;
    always @(posedge pclk) begin
        lb_q <= lb[{fb_y[0], fb_x[8:1]}];
        sel <= fb_x[0];
    end
    assign fb_rdata = sel ? lb_q[31:16] : lb_q[15:0];

    // pixel side: ask for row r + 1 at the start of row r, row 0 after the last row
    reg tgl;
    reg [9:0] want;
    always @(posedge pclk) begin
        if (preset) begin tgl <= 1'b0; want <= 10'd0; end
        else if (row_start && fb_y != FB_H - 1) begin tgl <= !tgl; want <= fb_y + 1'b1; end
        else if (row_start && fb_y == FB_H - 1) begin tgl <= !tgl; want <= 10'd0; end
    end
    // GPU side
    reg [2:0] ts;
    reg [9:0] row;
    reg [7:0] k;
    always @(posedge clk) begin
        if (reset) begin
            ts <= 3'd0; m_req <= 1'b0; shown <= base; field <= 1'b0;
        end else begin
            ts <= {ts[1:0], tgl};
            if (ts[2] != ts[1]) begin
                row <= want;               // stable: it changed two pclk edges before the toggle
                m_req <= 1'b1; if (want == 10'd0) begin shown <= base; field <= !field; end
                lb_wa <= {want[0], 8'd0};
            end
            if (m_ack) m_req <= 1'b0;
            if (m_rd_valid) lb_wa <= lb_wa + 1'b1;
        end
    end
    assign m_we = 1'b0;
    assign m_addr = shown + {row, 8'd0};
    assign m_nb = FB_W / 16;
endmodule
