// The AE350's memories: its data bus (DDR AHB, 64 bits) on the CPU's port of band_host_system (bursts of 32 bytes, as mcu/rv_pipe.sv's) through
// one line of 32 bytes, and its instruction bus (ROM AHB) from a block RAM. The buses' clocks are to be clk.
// sync: the line is written back and forgotten, then clean: before a command goes to the GPU, and before its status is read (the APB bridge).
module ae350_mem #(parameter ROM_AW = 11, parameter ROM_FILE = "") (     // 2^ROM_AW words of program
    input  wire        clk, reset,
    input  wire [31:0] haddr, input wire [1:0] htrans, input wire hwrite, input wire [2:0] hsize, input wire [63:0] hwdata,
    output wire [63:0] hrdata, output wire hready,
    input  wire [31:0] rom_haddr, input wire [1:0] rom_htrans, output reg [31:0] rom_hrdata, output wire rom_hready,
    input  wire        sync, output wire clean,
    output reg         m_req, output reg m_we, output wire [20:0] m_addr,
    input  wire        m_ack, m_wr_next, output reg [31:0] m_wdata,
    input  wire        m_rd_valid, input wire [31:0] m_rdata, input wire m_done
);
    // ---- the program
    (* ram_style = "block" *) reg [31:0] rom [0:(1 << ROM_AW) - 1];
    initial if (ROM_FILE != "") $readmemh(ROM_FILE, rom);
    always @(posedge clk) if (rom_htrans[1]) rom_hrdata <= rom[rom_haddr[ROM_AW+1:2]];
    assign rom_hready = 1'b1;
    // ---- data
    localparam S_RUN = 2'd0, S_WB = 2'd1, S_FILL = 2'd2;
    reg [1:0] st; reg d_v, d_w; reg [22:0] d_a; reg [2:0] d_sz;      // the access in its data phase
    reg valid, dirty; reg [17:0] tag; reg [2:0] k;
    reg [31:0] lo [0:3], hi [0:3];                  // the line: even and odd words
    wire hit = valid && tag == d_a[22:5];
    wire serve = d_v && st == S_RUN && hit;
    assign hready = !d_v || serve;
    assign hrdata = {hi[d_a[4:3]], lo[d_a[4:3]]};
    wire [7:0] strb = 8'((d_sz == 3'd0 ? 8'h01 : d_sz == 3'd1 ? 8'h03 : d_sz == 3'd2 ? 8'h0f : 8'hff) << d_a[2:0]);
    assign m_addr = {tag, 3'd0};
    assign clean = !valid && st == S_RUN && !d_v;
    wire fill_w = st == S_FILL && m_rd_valid;
    always @(posedge clk) begin
        for (int b = 0; b < 4; b = b + 1) begin
            if (fill_w && !k[0]) lo[k[2:1]][8*b +: 8] <= m_rdata[8*b +: 8]; else if (serve && d_w && strb[b]) lo[d_a[4:3]][8*b +: 8] <= hwdata[8*b +: 8];
            if (fill_w && k[0]) hi[k[2:1]][8*b +: 8] <= m_rdata[8*b +: 8]; else if (serve && d_w && strb[4+b]) hi[d_a[4:3]][8*b +: 8] <= hwdata[32 + 8*b +: 8];
        end
        if (m_wr_next) m_wdata <= k[0] ? hi[k[2:1]] : lo[k[2:1]];       // (the port takes it in the cycle after wr_next)
        if (m_wr_next || fill_w) k <= k + 3'd1;
        if (m_ack) m_req <= 1'b0;
        if (hready) begin d_v <= htrans[1]; d_w <= hwrite; d_a <= haddr[22:0]; d_sz <= hsize; end
        if (serve && d_w) dirty <= 1'b1;
        case (st)
            S_RUN: if (d_v && !hit) begin
                    k <= 3'd0; m_req <= 1'b1;
                    if (valid && dirty) begin st <= S_WB; m_we <= 1'b1; end
                    else begin st <= S_FILL; m_we <= 1'b0; tag <= d_a[22:5]; valid <= 1'b0; end
                end else if (!d_v && !htrans[1] && sync && valid) begin
                    if (dirty) begin k <= 3'd0; m_req <= 1'b1; m_we <= 1'b1; st <= S_WB; end else valid <= 1'b0;
                end
            S_WB: if (m_done) begin st <= S_RUN; dirty <= 1'b0; valid <= 1'b0; end
            S_FILL: if (m_done) begin st <= S_RUN; valid <= 1'b1; dirty <= 1'b0; end
            default: st <= S_RUN;
        endcase
        if (reset) begin st <= S_RUN; d_v <= 1'b0; valid <= 1'b0; dirty <= 1'b0; m_req <= 1'b0; end
    end
endmodule
