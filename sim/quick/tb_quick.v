`timescale 1ns/1ns
// Quick core test (sim/quick/run_quick.py): the band build's core_pipe_wide (quick_top.sv,
// flattened by yosys) with simple models around it, so a kernel runs in seconds.
// > MODE 1: compute kernel prog.hex on NBLK blocks of 4 threads (block b on the next free
//   warp), data memory = 32-bit words from din.hex at B0 and din1.hex at B1 (18-bit data
//   addresses map like syn/host/dmem_sd.sv). One access at a time, LAT cycles + 0..JIT.
//   Writes every written word, address and final value, to dout.txt.
// > MODE 2: fragment shader prog.hex on the quads in quads.hex ({y, x, cbase} per quad: lanes
//   x, x+1, x, x+1 / y, y, y+1, y+1), preloading R1 = cbase, R2 = x, R3 = y like the raster
//   launcher; constants from cmem.hex (32-bit words). TEX goes through a 3-deep queue and
//   comes back TLAT + 0..JIT cycles later (texel = a hash of {v, u}). Emits go to dout.txt
//   as "quad lane color z".
// Prints "QUICK cycles=N".
module tb;
    // test settings: run-time plusargs (+MODE=2 ...), so one build serves every test
    integer MODE = 1, NBLK = 4, NQ = 0;
    reg [31:0] seed_m, seed_t;
    integer B0 = 32'h0A0008, B1 = 32'h0B0000, B2 = 32'h040000, B3 = 32'h0E0000;
    integer LAT = 4, JIT = 0, TLAT = 6, SEED = 1;
    integer MAXCYC = 2000000, DIN2 = 0;
    integer ICF = 0, PLAT = 10;   // ICF = 1: 8-word program refills (core ICFILL) after PLAT cycles
    initial begin
        if ($value$plusargs("MODE=%d", MODE)) ; if ($value$plusargs("NBLK=%d", NBLK)) ; if ($value$plusargs("NQ=%d", NQ)) ;
        if ($value$plusargs("B0=%d", B0)) ; if ($value$plusargs("B1=%d", B1)) ; if ($value$plusargs("B2=%d", B2)) ;
        if ($value$plusargs("B3=%d", B3)) ; if ($value$plusargs("LAT=%d", LAT)) ; if ($value$plusargs("JIT=%d", JIT)) ;
        if ($value$plusargs("TLAT=%d", TLAT)) ; if ($value$plusargs("SEED=%d", SEED)) ;
        if ($value$plusargs("MAXCYC=%d", MAXCYC)) ; if ($value$plusargs("DIN2=%d", DIN2)) ; if ($value$plusargs("ICF=%d", ICF)) ; if ($value$plusargs("PLAT=%d", PLAT)) ;
        seed_m = SEED; seed_t = SEED + 7;
    end
    localparam integer SDN = 2097152;

    reg clk = 0, reset = 1;
    always #5 clk = ~clk;
    reg [2:0] warp_reset = 0, start = 0;
    wire [2:0] done;
    reg [23:0] block_id = 0;
    wire p_valid; wire [9:0] p_addr; reg p_ready = 0; reg [31:0] p_data = 0;
    wire [3:0] d_rv, d_wv; wire [71:0] d_ra, d_wa; reg [3:0] d_rr = 0, d_wr = 0; reg [63:0] d_rd = 0; wire [63:0] d_wd;
    reg [2:0] pl_we = 0; reg [4:0] pl_ra = 0; reg [63:0] pl_d = 0;
    wire tq_valid; wire [1:0] tq_w; wire [4:0] tq_rd; wire [63:0] tq_a; wire tr_ready, pl_ok;
    reg tq_pop = 0, tr_valid = 0; reg [1:0] tr_w = 0; reg [4:0] tr_rd = 0; reg [63:0] tr_d = 0;
    wire emit_valid; wire [1:0] emit_w; wire [63:0] emit_color, emit_z;
    wire [6:0] c_raddr; reg [31:0] c_q = 0;

    quick_top dut (.r_mode(MODE == 2), .clk(clk), .reset(reset), .warp_reset(warp_reset), .start(start), .done(done), .block_id(block_id),
        .p_valid(p_valid), .p_addr(p_addr), .p_ready(p_ready), .p_data(p_data),
        .d_rv(d_rv), .d_ra(d_ra), .d_rr(d_rr), .d_rd(d_rd), .d_wv(d_wv), .d_wa(d_wa), .d_wd(d_wd), .d_wr(d_wr),
        .pl_we(pl_we), .pl_ra(pl_ra), .pl_d(pl_d),
        .tq_valid(tq_valid), .tq_w(tq_w), .tq_rd(tq_rd), .tq_a(tq_a), .tq_pop(tq_pop), .tr_ready(tr_ready), .pl_ok(pl_ok),
        .tr_valid(tr_valid), .tr_w(tr_w), .tr_rd(tr_rd), .tr_d(tr_d),
        .emit_valid(emit_valid), .emit_w(emit_w), .emit_color(emit_color), .emit_z(emit_z),
        .c_raddr(c_raddr), .c_q(c_q));

    reg [31:0] pmem [0:1023];
    reg [31:0] cmem [0:127];
    reg [31:0] sd [0:SDN-1];
    reg touched [0:SDN-1];
    reg [47:0] quads [0:4095];
    integer i, cycles, rnd, f;
    // xorshift32 instead of $random: Icarus and Verilator give the same sequence
    function automatic [31:0] xs(input [31:0] x);
        reg [31:0] y;
        begin y = x ^ (x << 13); y = y ^ (y >> 17); xs = y ^ (y << 5); end
    endfunction

    // ---- program memory: one cycle, or (ICF) an 8-word burst of the aligned line after PLAT cycles
    reg pb = 0; integer pk = 0;
    always @(posedge clk) begin
        c_q <= cmem[c_raddr];
        if (!ICF) begin
            p_ready <= p_valid && !p_ready;
            p_data <= pmem[p_addr];
        end else begin
            p_ready <= 1'b0;
            if (!pb) begin if (p_valid) begin pb <= 1'b1; pk <= -PLAT; end end
            else begin
                pk <= pk + 1;
                if (pk >= 0 && pk < 8) begin p_ready <= 1'b1; p_data <= pmem[{p_addr[9:3], pk[2:0]}]; end
                if (pk == 9) pb <= 1'b0;
            end
        end
    end

    // ---- data memory
    function [31:0] maddr(input [17:0] a);
        reg [31:0] rb;
        begin
            case (a[17:16])
                2'd0: rb = a[15] ? B1 : B0;
                2'd1: rb = B1;
                2'd2: rb = B2;
                default: rb = B3;
            endcase
            maddr = rb + ((a[17:16] != 2'd0) ? a[15:1] : a[14:1]);
        end
    endfunction
    integer m_busy = 0, m_lane = 0, m_left = 0, m_last = 3;
    integer k, l;
    reg [31:0] wa_, w32;
    always @(posedge clk) begin
        d_rr <= 0; d_wr <= 0;
        if (!reset) begin
            if (m_busy) begin
                if (m_left > 0) m_left <= m_left - 1;
                else begin
                    m_busy <= 0;
                    if (d_rv[m_lane]) begin
                        wa_ = maddr(d_ra[18 * m_lane +: 18]);
                        w32 = sd[wa_];
                        d_rd[16 * m_lane +: 16] <= d_ra[18 * m_lane] ? w32[31:16] : w32[15:0];
                        d_rr[m_lane] <= 1'b1;
                    end else if (d_wv[m_lane]) begin
                        wa_ = maddr(d_wa[18 * m_lane +: 18]);
                        w32 = sd[wa_];
                        if (d_wa[18 * m_lane]) w32[31:16] = d_wd[16 * m_lane +: 16]; else w32[15:0] = d_wd[16 * m_lane +: 16];
                        sd[wa_] = w32;
                        touched[wa_] = 1'b1;
                        d_wr[m_lane] <= 1'b1;
                    end
                end
            end else begin
                // next lane with a request (not one just answered: its valid drops this edge)
                for (k = 1; k <= 4; k = k + 1) begin
                    l = (m_last + k) % 4;
                    if (!m_busy && (d_rv[l] || d_wv[l]) && !d_rr[l] && !d_wr[l]) begin
                        m_busy = 1; m_lane = l; m_last = l;
                        seed_m = xs(seed_m); rnd = seed_m;
                        m_left = LAT - 2 + ((JIT > 0) ? ((rnd & 32'h7fffffff) % (JIT + 1)) : 0);
                        if (m_left < 0) m_left = 0;
                    end
                end
            end
        end
    end

    // ---- texture queue (MODE 2)
    reg [1:0] q_w [0:3]; reg [4:0] q_rd [0:3]; reg [63:0] q_a [0:3];
    integer q_n = 0, t_busy = 0, t_left = 0;
    function [15:0] texel(input [15:0] a);
        texel = (a * 16'h9E37) ^ (a >> 3) ^ 16'h5A5A;
    endfunction
    always @(posedge clk) begin
        tq_pop <= 0;
        if (!reset) begin
            if (tr_valid) begin
                if (tr_ready) begin        // taken this cycle
                    tr_valid <= 0; tq_pop <= 1;
                    for (k = 0; k < 3; k = k + 1) begin q_w[k] = q_w[k + 1]; q_rd[k] = q_rd[k + 1]; q_a[k] = q_a[k + 1]; end
                    q_n = q_n - 1;
                end
            end else if (t_busy) begin
                if (t_left > 0) t_left = t_left - 1;
                else begin
                    t_busy = 0;
                    tr_valid <= 1; tr_w <= q_w[0]; tr_rd <= q_rd[0];
                    for (k = 0; k < 4; k = k + 1) tr_d[16 * k +: 16] <= texel(q_a[0][16 * k +: 16]);
                end
            end else if (q_n > 0) begin
                t_busy = 1;
                seed_t = xs(seed_t); rnd = seed_t;
                t_left = TLAT - 2 + ((JIT > 0) ? ((rnd & 32'h7fffffff) % (JIT + 1)) : 0);
                if (t_left < 0) t_left = 0;
            end
            if (tq_valid) begin
                if (q_n >= 4) begin $display("QUICK ERROR tex queue overflow"); $finish; end
                q_w[q_n] = tq_w; q_rd[q_n] = tq_rd; q_a[q_n] = tq_a; q_n = q_n + 1;
            end
        end
    end

    // ---- launcher
    integer next = 0, nlaunch, finished = 0, w, ph [0:2], qid [0:2], qid_e [0:2];
    reg [2:0] busy = 0;
    reg launching;
    always @(posedge clk) begin
        warp_reset <= 0;
        if (!reset) begin
            if (pl_we != 0 && pl_ok) pl_we <= 0;     // written this cycle
            launching = 0;
            for (w = 0; w < 3; w = w + 1) if (busy[w] && ph[w] <= 5) launching = 1;
            for (w = 0; w < 3; w = w + 1) begin
                if (busy[w]) begin
                    // ph: 1 reset, 2..4 preload (MODE 2), then start; running until done
                    if (ph[w] == 1) begin
                        ph[w] = (MODE == 2) ? 2 : 5;
                    end else if (ph[w] >= 2 && ph[w] <= 4 && !(pl_we[w] && !pl_ok)) begin
                        pl_we[w] <= 1'b1;
                        pl_ra <= ph[w] - 1;
                        for (k = 0; k < 4; k = k + 1)
                            pl_d[16 * k +: 16] <= (ph[w] == 2) ? quads[qid[w]][15:0] :
                                                  (ph[w] == 3) ? (quads[qid[w]][31:16] + (k & 1)) : (quads[qid[w]][47:32] + (k >> 1));
                        ph[w] = ph[w] + 1;
                    end else if (ph[w] == 5 && !(pl_we[w] && !pl_ok)) begin
                        start[w] <= 1'b1; ph[w] = 6; qid_e[w] = qid[w];   // emits until now were the last quad's
                    end else if (ph[w] == 6) begin
                        ph[w] = 7;
                    end else if (done[w]) begin
                        busy[w] = 0; finished = finished + 1;
                    end
                end
                if (!busy[w] && next < nlaunch && !launching) begin
                    busy[w] = 1; ph[w] = 1; qid[w] = next; next = next + 1; launching = 1;
                    warp_reset[w] <= 1'b1; start[w] <= 1'b0;
                    block_id[8 * w +: 8] <= qid[w];
                end
            end
        end
    end

    // ---- emits
    always @(posedge clk)
        if (!reset && emit_valid)
            for (k = 0; k < 4; k = k + 1)
                $fdisplay(f, "%0d %0d %h %h", qid_e[emit_w], k, emit_color[16 * k +: 16], emit_z[16 * k +: 16]);

    initial begin
        for (i = 0; i < 1024; i = i + 1) pmem[i] = 0;
        for (i = 0; i < 128; i = i + 1) cmem[i] = 0;
        $readmemh("prog.hex", pmem);
        if (MODE == 1) begin
            for (i = 0; i < SDN; i = i + 1) begin sd[i] = 0; touched[i] = 0; end
            $readmemh("din.hex", sd, B0);
            $readmemh("din1.hex", sd, B1);
            if (DIN2) $readmemh("din2.hex", sd, B2);   // setup: the shared-memory slots
            nlaunch = NBLK;
        end else begin
            $readmemh("cmem.hex", cmem);
            $readmemh("quads.hex", quads);
            nlaunch = NQ;
        end
        f = $fopen("dout.txt", "w");
        repeat (5) @(posedge clk);
        #1 reset = 0;
        cycles = 0;
        while (!(next == nlaunch && busy == 0) && cycles < MAXCYC) begin
            @(posedge clk); #1 cycles = cycles + 1;      // #1: after this edge's updates (no race with busy)
        end
        repeat (20) @(posedge clk);                       // the last EMIT reaches the ROP after its warp is done
        if (cycles >= MAXCYC) $display("QUICK TIMEOUT launched=%0d busy=%b done=%b", next, busy, done);
        else $display("QUICK cycles=%0d", cycles);
        if (MODE == 1)
            for (i = 0; i < SDN; i = i + 1) if (touched[i]) $fdisplay(f, "%h %h", i, sd[i]);
        $fclose(f);
        $finish;
    end
endmodule
