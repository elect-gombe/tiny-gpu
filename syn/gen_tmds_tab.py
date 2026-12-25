"""Writes src/tmds_tab.sv, the TMDS encoder as block RAM tables (video_dvi.sv). Usage: python3 syn/gen_tmds_tab.py > src/tmds_tab.sv"""
CTRL = (0b1101010100, 0b0010101011, 0b0101010100, 0b1010101011)

def enc(d, cnt):
    """DVI 1.0, 3.2.2: a byte and the running disparity / 2 -> the symbol, the next disparity (never outside -4 .. 4)"""
    n1 = bin(d).count('1'); xn = n1 > 4 or n1 == 4 and not d & 1; q = [d & 1]
    for i in range(1, 8): q.append(q[-1] ^ (d >> i & 1) ^ xn)
    m = sum(b << i for i, b in enumerate(q)); q8 = int(not xn); diff = sum(q) - 4
    if cnt == 0 or diff == 0: return (1 - q8) << 9 | q8 << 8 | (m if q8 else m ^ 255), cnt + (diff if q8 else -diff)
    if (cnt > 0) == (diff > 0): return 1 << 9 | q8 << 8 | m ^ 255, cnt + q8 - diff
    return q8 << 8 | m, cnt - (1 - q8) + diff

def word(six, a):
    """{disparity 4, colour 6} or {disparity 4, blank, colour 5 or syncs 2} -> {next disparity 4, symbol ^ CTRL[0]}"""
    c = (a >> 6 ^ 8) - 8; d = a & 63
    if not six and d & 32: return CTRL[d & 3] ^ CTRL[0]
    if abs(c) > 4: return 0
    q, n = enc(d << 2 | d >> 4 if six else (d & 31) << 3 | (d & 31) >> 2, c); assert abs(n) <= 4
    return (n & 15) << 10 | q ^ CTRL[0]

def main():
    print('''`default_nettype none
`timescale 1ns/1ns

// The TMDS encoder's table (written by syn/gen_tmds_tab.py), one block RAM with two read ports, registered.
// SIX = 0: a = {disparity / 2, blank, 5-bit colour or 3'd0, vsync, hsync}; SIX = 1: a = {disparity / 2, 6-bit colour}. q = {next disparity / 2, symbol ^ 10'h354}: rst gives 0,
// the symbol of a blank without syncs and disparity 0.
module tmds_tab #(parameter SIX = 0) (
    input  wire clk,
    input  wire rst,
    input  wire [9:0] a,
    output wire [13:0] q,
    input  wire rst_b,
    input  wire [9:0] b,
    output wire [13:0] qb
);''')
    for i in range(64):
        w = ["256'h" + ''.join('%04x' % word(s, i * 16 + j) for j in range(15, -1, -1)) for s in (1, 0)]
        print('    localparam [255:0] I%02X = SIX ? %s : %s;' % (i, *w))
    print('''`ifdef TG_GOWIN
    wire [15:0] o, ob;
    assign q = o[13:0]; assign qb = ob[13:0];
    DPB #(.READ_MODE0(1'b0), .READ_MODE1(1'b0), .WRITE_MODE0(2'b00), .WRITE_MODE1(2'b00), .BIT_WIDTH_0(16), .BIT_WIDTH_1(16),
        .BLK_SEL_0(3'b000), .BLK_SEL_1(3'b000), .RESET_MODE("SYNC"),
        ''' + ', '.join('.INIT_RAM_%02X(I%02X)' % (i, i) for i in range(64)) + ''') r (
        .DOA(o), .DOB(ob), .DIA(16'd0), .DIB(16'd0), .ADA({a, 4'b0011}), .ADB({b, 4'b0011}), .WREA(1'b0), .WREB(1'b0),
        .CLKA(clk), .CLKB(clk), .CEA(1'b1), .CEB(1'b1), .OCEA(1'b1), .OCEB(1'b1), .RESETA(rst), .RESETB(rst_b), .BLKSELA(3'b000), .BLKSELB(3'b000));
`else
    localparam [16383:0] T = {''' + ', '.join('I%02X' % i for i in range(63, -1, -1)) + '''};
    (* rom_style = "block" *) reg [13:0] tab [0:1023];
    initial for (int i = 0; i < 1024; i = i + 1) tab[i] = T[i * 16 +: 14];
    reg [13:0] r, rb;
    always @(posedge clk) begin r <= rst ? 14'd0 : tab[a]; rb <= rst_b ? 14'd0 : tab[b]; end
    assign q = r; assign qb = rb;
`endif
endmodule''')
main()
