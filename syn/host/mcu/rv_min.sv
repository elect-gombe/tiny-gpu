`default_nettype none
// A SMALL RISC-V (RV32I without byte and halfword loads and stores, CSRs and traps) that gives the GPU its commands, so that the board runs without a host.
// > One block RAM of 512 words holds the registers (words 0 .. 31: x0 .. x31) and the program with its data (from byte 128 on, where it starts; with START = 480 the last 32 words are the loader boot.S). Nothing else is memory.
// > Five cycles an instruction; a taken branch, a jump or a store 6, a load 7, a shift 5 + its distance. An access outside of the block RAM (address bit 31) waits for io_ready.
// > Loads and stores are of words; the program must not have others (mk.sh looks for them).
module rv_min #(
    parameter INIT = "",            // $readmemh, 512 words; the first 32 are zero
    parameter [8:0] START = 9'd32   // the word where it starts
) (
    input wire clk,
    input wire reset,
    output wire io_we, output wire io_re, output wire [9:0] io_a, output wire [31:0] io_d,
    input wire [31:0] io_q, input wire io_ready
);
    localparam S_F = 3'd0, S_D = 3'd1, S_A = 3'd2, S_B = 3'd3, S_X = 3'd4, S_M = 3'd5, S_L = 3'd6, S_J = 3'd7;
    reg [2:0] st;
    reg [8:0] pc;                                       // in words
    reg [31:0] ir, a, b, sd;
    (* ram_style = "block", no_rw_check *) reg [31:0] m [0:511];
    initial if (INIT != "") $readmemh(INIT, m);
    reg [31:0] q;
    wire [4:0] op = ir[6:2]; wire [2:0] f3 = ir[14:12];
    wire LUI = op == 5'b01101, AUIPC = op == 5'b00101, JAL = op == 5'b11011, JALR = op == 5'b11001, BR = op == 5'b11000, LD = op == 5'b00000, ST = op == 5'b01000, ALUI = op == 5'b00100, ALUR = op == 5'b01100;
    wire [31:0] imm = {ir[31], (LUI || AUIPC) ? ir[30:20] : {11{ir[31]}},
        (LUI || AUIPC || JAL) ? ir[19:12] : {8{ir[31]}},
        (LUI || AUIPC) ? 1'b0 : JAL ? ir[20] : BR ? ir[7] : ir[31],
        (LUI || AUIPC) ? 6'd0 : ir[30:25],
        (LUI || AUIPC) ? 4'd0 : (BR || ST) ? ir[11:8] : ir[24:21],
        (LUI || AUIPC || JAL || BR) ? 1'b0 : ST ? ir[7] : ir[20]};
    // the one adder: sums, differences and comparisons, addresses, jump targets
    wire cmp = BR || (ALUI || ALUR) && f3[2:1] == 2'b01;
    wire sub = (st == S_X) && (cmp || ALUR && ir[30] && f3 == 3'd0);
    wire [32:0] sum = {1'b0, a} + {1'b0, b ^ {32{sub}}} + {32'd0, sub};
    wire eq = (a ^ b) == 32'd0;
    wire ltu = !sum[32], lt = (a[31] != b[31]) ? a[31] : sum[31];
    wire take = (f3[2] ? (f3[1] ? ltu : lt) : eq) ^ f3[0];
    wire sh = (ALUI || ALUR) && f3[1:0] == 2'b01;
    reg [4:0] sc;                                       // shifts to go
    wire [31:0] logic_ = f3[2:1] == 2'b10 ? a ^ b : f3[0] ? a & b : a | b;       // (4: XOR, 6: OR, 7: AND; 5 and 1 are shifts)
    wire [31:0] res = sh ? a : cmp ? {31'd0, f3[0] ? ltu : lt} : ((ALUI || ALUR) && f3[2]) ? logic_ : sum[31:0];
    wire link = JAL || JALR;
    wire [8:0] pc1 = pc + 9'd1;
    wire far = a[31];                                   // S_M, S_L: a is the address
    wire x_go = st == S_X && !(sh && sc != 5'd0);
    wire wr_rd = ((x_go && !BR && !LD && !ST) || (st == S_L)) && ir[11:7] != 5'd0;
    wire wr_m = st == S_M && ST && !far;
    wire [31:0] wd = wr_m ? sd : st == S_L ? (far ? io_q : q) : link ? {21'd0, pc1, 2'd0} : res;
    assign io_we = st == S_M && ST && far, io_re = st == S_L && far, io_a = a[9:0], io_d = sd;
    wire [8:0] wa = wr_m ? a[10:2] : {4'd0, ir[11:7]};
    wire [8:0] ra = st == S_D ? {4'd0, q[19:15]} : st == S_A ? {4'd0, ir[24:20]} : st == S_M ? a[10:2] : pc;
    always @(posedge clk) begin
        if ((wr_rd && !(st == S_L && far && !io_ready)) || wr_m) m[wa] <= wd;
        q <= m[ra];
    end
    always @(posedge clk) begin
        case (st)
            S_F: st <= S_D;                             // the word at pc is read
            S_D: begin ir <= q; st <= S_A; end
            S_A: begin a <= AUIPC ? {21'd0, pc, 2'd0} : LUI ? 32'd0 : q; st <= S_B; end
            S_B: begin b <= (ALUR || BR) ? q : imm; sc <= ALUR ? q[4:0] : ir[24:20]; sd <= q; st <= S_X; end
            S_X: if (sh && sc != 5'd0) begin
                    sc <= sc - 5'd1; a <= f3[2] ? {ir[30] && a[31], a[31:1]} : {a[30:0], 1'b0};
                end else if (JAL || BR && take) begin a <= {21'd0, pc, 2'd0}; b <= imm; st <= S_J; end
                else if (LD || ST) begin a <= sum[31:0]; st <= S_M; end
                else begin pc <= JALR ? sum[10:2] : pc1; st <= S_F; end
            S_M: if (LD) st <= S_L; else if (!far || io_ready) begin pc <= pc1; st <= S_F; end
            S_L: if (!far || io_ready) begin pc <= pc1; st <= S_F; end
            S_J: begin pc <= sum[10:2]; st <= S_F; end
        endcase
        if (reset) begin st <= S_F; pc <= START; end
    end
endmodule
