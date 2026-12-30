`default_nettype none
`timescale 1ns/1ns

// FRAME SCAN-OUT FROM SDRAM: feeds video_dvi from a frame in SDRAM (band rendering).
// > Two line buffers in one BSRAM (written on the GPU clock, read on the pixel clock). While
//   the video shows row r from one of them, row r + 1 is read from SDRAM (FB_W / 2 words,
//   one request of FB_W / 16 bursts at base + row * 256) into the other. Row 0 is read during
//   the vertical blanking.
// > The pixel side asks by toggling a flag (row number held with it); the GPU side sees the
//   toggle two flops later.
// > TILE = 1: the picture's size is a signal: wide 0: 320 x 240, every pixel as 2 x 2 (a line has 256 words of the memory), 1: 640 x 480
//   (512 words). fb_x, fb_y are the screen's then. A line of the screen is 5 pieces of 128 pixels, 32 or 64 words; the block RAM is a ring of 8.
//   The pixel side says when it has left a piece (then the next one is read into its place) and when the frame is over (the first 8 follow).
module fb_scan #(
    parameter MA = 21,             // bits of a memory address (32-bit words): 21: 8 MB, 26: 256 MB
    parameter TILE = 0,
    parameter FB_W = 320,
    parameter FB_H = 240
) (
    input wire clk,                    // GPU / SDRAM clock
    input wire reset,
    input wire wide,                   // TILE; taken with base
    input wire [MA-1:0] base,            // SDRAM word address of the frame, taken when row 0 is read (in the vertical blanking)
    output reg [MA-1:0] shown,           // the one on the screen
    output reg field,                  // changes with every frame of the screen, when base is taken
    // SDRAM client port
    output reg m_req,
    output wire m_we,
    output wire [MA-1:0] m_addr,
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
generate if (!TILE) begin : dbl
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
end else begin : ring
    reg [31:0] lb [0:511];
    reg [8:0] lb_wa;
    reg [31:0] lb_q;
    reg sel;
    reg [2:0] rb;                      // the row's first piece
    reg w; reg [1:0] ws; wire wp = ws[1];                             // this frame's size; on the pixel clock
    always @(posedge clk) if (m_rd_valid) lb[lb_wa] <= m_rdata;
    always @(posedge pclk) begin
        lb_q <= lb[{rb + fb_x[9:7], wp ? fb_x[6:1] : {1'b0, fb_x[6:2]}}];
        sel <= wp ? fb_x[0] : fb_x[1];
    end
    assign fb_rdata = sel ? lb_q[31:16] : lb_q[15:0];
    // pixel side (fb_x stays at 640 beside a line, fb_y at 480 below the picture)
    reg tgl, ftg, x6, vis;
    always @(posedge pclk) begin
        x6 <= fb_x[6]; vis <= fb_y < 10'd480; ws <= {ws[0], w};
        if (preset) begin tgl <= 1'b0; ftg <= 1'b0; rb <= 3'd0; end
        else begin
            if (vis && x6 && !fb_x[6]) begin tgl <= !tgl; if (fb_x[9:7] == 3'd5) rb <= rb + 3'd5; end
            if (vis && fb_y == 10'd480) begin ftg <= !ftg; rb <= 3'd0; end
        end
    end
    // GPU side
    reg [2:0] ts, fs;
    reg [3:0] room;                    // pieces to read
    reg [2:0] piece;                   // the ring's place for it
    reg [9:0] row; reg [2:0] pc;       // the next one
    reg run;                           // one is on its way
    reg fr;                            // a new frame waits for it
    wire go = !run && !fr && room != 4'd0 && row != 10'd480;
    always @(posedge clk) begin
        if (reset) begin
            ts <= 3'd0; fs <= 3'd0; m_req <= 1'b0; run <= 1'b0; fr <= 1'b1; room <= 4'd0; shown <= base; field <= 1'b0;
        end else begin
            ts <= {ts[1:0], tgl}; fs <= {fs[1:0], ftg};
            if (fs[2] != fs[1]) fr <= 1'b1;
            if (fr && !run) begin
                fr <= 1'b0; shown <= base; field <= !field; w <= wide; room <= 4'd8; row <= 10'd0; pc <= 3'd0; piece <= 3'd0;
            end else room <= room + 4'(ts[2] != ts[1]) - 4'(go);
            if (go) begin m_req <= 1'b1; run <= 1'b1; lb_wa <= {piece, 6'd0}; piece <= piece + 3'd1; end
            if (m_ack) begin
                m_req <= 1'b0; pc <= pc + 3'd1;
                if (pc == 3'd4) begin pc <= 3'd0; row <= row + 10'd1; end
            end
            if (m_done) run <= 1'b0;
            if (m_rd_valid) lb_wa <= lb_wa + 1'b1;
        end
    end
    assign m_we = 1'b0;
    assign m_addr = shown + (w ? MA'({row, pc, 6'd0}) : MA'({row[9:1], pc, 5'd0}));
    assign m_nb = w ? 6'd8 : 6'd4;
end endgenerate
endmodule
