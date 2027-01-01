`default_nettype none
// SPI SLAVE HOST PORT (mode 0, MSB first) for band_system: SCLK, MOSI and CS_n are
// oversampled in clk (no extra clock domain), so SCLK must stay <= clk / 8 (7.8 MHz at 63 MHz).
// A frame is one CS_n-low period: byte 0 command, bytes 1..3 a 24-bit argument A (big endian),
// then 32-bit data words (big endian) from byte 4 on.
//   01 REG    A[4:0] register; each data word is written to it (host registers of raster.sv),
//             a word waits for reg_ready (status bit 3 shows a write still pending)
//   02 STATUS MISO bytes 1.. : status byte {2'b0, done, mem_busy, reg_pend, reg_ready, busy, scan_busy}
//   03 MEMWR  A[MA-1:0] SDRAM word address (multiple of 8); exactly 8 data words, then one SDRAM
//             burst write is started (status mem_busy until done)
//   04 MEMRD  A[MA-1:0]: one 8-word SDRAM burst read into the read buffer (mem_busy until done)
//   05 RDBUF  MISO bytes 4..35: the 8 words of the read buffer (bytes 1..3 are don't care)
//   (06 PROG is gone: the program is in SDRAM at pbase, written with MEMWR, see CTRL A = 6)
//   07 CTRL   A[0] = 0: data word bit 0 holds the GPU in reset, bit 1 is the compute start
//             (level, gpu.start; done is status bit 5; reset the GPU to run the next kernel)
//             bit 3: a GPU that does not come to its end, a list too: everything of it starts anew, 4,096 cycles, no command in that time (the CPU: bit 24 of the status word). Bit 0 alone does not stop a list
//             A[1:0] = 1: data word bits 7:0 go to the device control register (thread count;
//             write it after releasing the GPU reset, the reset clears it)
//             bits 28:16: entries of the list dmem_sd's DMA reads (0: unknown, it reads ahead past the end)
//             A[1:0] = 2: data word bits 20:0 = compute data base: data word D of the kernels is
//             SDRAM word base + D[14:0] / 2 for D[15] = 0 (base a multiple of 8; after reset 0x1C0000)
//             A[1:0] = 3: the same for D[15] = 1 (base1, after reset 0x1D0000)
//             A[2:0] = 4, 5: base2, base3 (regions 2 and 3 of the 18-bit data address, dmem_sd.sv)
//             A[2:0] = 6: data word bits 20:10 = program base: instruction k is SDRAM word pbase + k
//             (up to 1024 words, a multiple of 1024; after reset 0x1BFC00). The instruction cache is
//             cleared by the GPU reset, so write the program while the GPU is held in reset.
//             A[2:0] = 7: data word bits 20:3 = launch list: descriptors of 8 SDRAM words, run one after the
//             other without the host; done (status bit 5) shows after the last one. Words: 0 bit 0: the last one, bit 1: 16 words more
//             (8 .. 23), which go to host register 12, the constants 16 .. 31, before the kernel starts,
//             1 {bit 30: records of one slot, bit 29: of four (dmem_mb.sv), entries of the list (0: unknown), thread count}, 2..5 base .. base3, 6 program base, 7 unused. Each one resets the GPU
//             (clears the instruction cache) and starts the kernel. Do not write CTRL 0..6 until it is done.
// spi_host_x (Tang Console 138K): the launch list is read ahead. While a kernel runs, the next descriptor is already here (nx_*), and the data memory
// fetches its list; the kernel starts as soon as the last one has finished, while that one's records still go out. Kernels start only through the list.
//
// MCU = 1: a CPU on the chip (mcu/rv_pipe.sv) gives the same commands, x_we / x_a / x_d (a store a command, as in the 20K's spi_host.sv): x_a 0..31 REG,
// 32..39 CTRL, 64..71 MEMWR's words (the eighth starts the burst; the address: a store to 128), 131 MEMRD. CTRL 0 bit 2 from the SPI lets the CPU go.
// A pass in the list (word 0 bit 2): 32 words. 0 {bit 2, bit 0: the last one}, 1 number of pairs << 16, 2 .. 5 bases, 6 program base, 7 unused; 8 .. 15 the host registers
// 0, 1a, 1b, 17, 2, 1c, 1d, 1f; 16 .. 31 the constants (register 12). It starts when everything before it is written and the raster unit is idle, and the next one of the list
// when its picture is written.
// A GROUP: word 0 bits 11:8 of a pass: how many more passes after it (each its 32 words) go into the same picture: tile by tile, all of them in each (band_ctl.sv GRP). The first one's
// size, picture and clear colour (2, 1c, 17) count for all; every one's word 7: 3:0, 7:4 the first and last column, 11:8, 15:12 row of the tiles it reaches, 16 its depth starts afresh,
// 23:20 its program's number (the same number: the same program). The first one's bit 0 counts for the group. A list that ends with a pass is done (status bit 5) then too. l_n: how many of the list are done.
module spi_host_x #(parameter MA = 21, parameter MCU = 0, parameter PAIRED = 0) (
    output reg [1:0] l_cnt, input wire [1:0] l_cnt_i,      // (PAIRED) launches finished and written back; the other core's
    output reg l_split,                // this launch's threads are shared out (it has no list: nothing of it is in the on-chip memories)
    input wire clk,
    input wire reset,
    input wire sclk, input wire mosi, input wire cs_n,
    output reg miso,
    input wire [7:0] status,
    output reg reg_we, output reg [4:0] reg_addr, output reg [31:0] reg_wdata,
    input wire reg_ready,
    output reg reg_pend,
    output reg wb_we, output wire [2:0] wb_a, output wire [31:0] wb_d,
    output wire [2:0] rb_a, input wire [31:0] rb_q,
    output reg m_go, output reg m_we, output reg [MA-1:0] m_addr,
    output reg ctl_reset,
    output reg hard,                   // CTRL A = 0, bit 3: all of the GPU starts anew (band_host_system.sv)
    output reg ctl_start,
    output reg dcr_we, output reg [9:0] dcr_d,
    output reg [12:0] n_ent,           // entries of the launch's list (0: not told)
    output reg [MA-1:0] dbase,
    output reg [MA-1:0] dbase1,
    output reg [MA-1:0] dbase2,
    output reg [MA-1:0] dbase3,
    output reg [MA-9:0] pbase,         // program base bits MA-1:8
    // launch list: a read of 8 words at l_addr (l_req until l_ack); words on l_we / l_d
    output reg l_req, output reg [MA-4:0] l_addr, input wire l_ack,
    input wire l_we, input wire [31:0] l_d, input wire l_end,
    output reg mcu_run,
    input wire x_we, input wire [7:0] x_a, input wire [31:0] x_d,
    input wire k_done,                 // the kernel (and its write-back) is done
    output wire l_busy,
    output reg [3:0] grp, output reg [3:0] ic_id, output reg pt_we, output reg [1:0] pt_f, output reg [3:0] pt_i, output reg [31:0] pt_d, input wire sw_req, input wire sw_rdy, input wire [3:0] sw_p, output reg sw_done,
    input wire r_busy, output reg l_pd, output reg [11:0] l_n,      // the raster unit works; the last one done was a pass; how many of the list are done
    output reg l_first,                // a list's first launch or one of the host's: the data cache drops its lines (the host may have written)
    output reg l_keep,                 // in reset, the instruction cache keeps its words (not at a list's first launch, nor when another program comes into its half)
    output wire nx_new, output wire nx_rec, output reg [1:0] nx_md, output reg nx_h, output reg [12:0] nx_ent, output reg [MA-1:0] nx_b1, input wire nx_take,       // the next launch's list, until the data memory has taken it
    output reg l_go,                   // the next launch is the current one from now on
    input wire l_ok, input wire l_ybusy, input wire l_idle, input wire pf_idle    // it may start; everything has been written; no instruction read is on its way
);
    reg [2:0] s_ck; reg [1:0] s_cs, s_mo;
    reg [9:0] ic_p [1:0]; reg [1:0] ic_v;      // a launch list's program in each half of the instruction cache (pbase[2]: core_pipe_wide.sv ic_ctx)
    always @(posedge clk) begin s_ck <= {s_ck[1:0], sclk}; s_cs <= {s_cs[0], cs_n}; s_mo <= {s_mo[0], mosi}; end
    wire rise = (s_ck[2:1] == 2'b01) && !s_cs[1];
    wire fall = (s_ck[2:1] == 2'b10) && !s_cs[1];
    reg [2:0] bc;                      // bits of the current byte
    reg [5:0] n;                       // byte number (stays in 60..63 once there)
    reg [31:0] sr;                     // last 32 bits in
    reg [2:0] cmd;
    reg [7:0] ob;
    reg wdone;                         // a data word is complete in sr
    // launch list
    localparam L_IDLE = 3'd0, L_RD = 3'd1, L_REL = 3'd2, L_THR = 3'd3, L_GO = 3'd4, L_RUN = 3'd5, L_RST = 3'd6, L_CN = 3'd7, L_PS = 4'd8, L_GT = 4'd9, L_SW = 4'd10;
    // a group: where its first pass is; the pass and block that is read (g_w: on its way; g_f: all four are in gb); the word
    reg [MA-4:0] g_at; reg [3:0] g_i, nx_g, nx_id; reg [1:0] g_b; reg g_w, g_f; reg [2:0] g_k, g_d; reg [5:0] g_r; (* ram_style = "distributed" *) reg [31:0] gb [0:31]; wire [31:0] gq = gb[g_r[4:0]];
    wire g_on = ls == L_GT || ls == L_SW, c_gp = c_ps && grp != 4'd0;
    always @(posedge clk) if (l_we && ls == L_SW) gb[{g_b, g_k}] <= l_d;
    reg nx_ps, c_ps, l_gd; reg [2:0] pk; reg [4:0] pc; reg [15:0] p_n;      // the next one is a pass; the current one is; its number of pairs
    function automatic [4:0] preg(input [2:0] k); case (k) 3'd0: preg = 5'h00; 3'd1: preg = 5'h1a; 3'd2: preg = 5'h1b; 3'd3: preg = 5'h17; 3'd4: preg = 5'h02; 3'd5: preg = 5'h1c; 3'd6: preg = 5'h1d; default: preg = 5'h1f; endcase endfunction
    reg [3:0] ls; reg [2:0] lk; reg l_last;
    reg [1:0] l_c; reg nx_c;             // l_c: reads of 8 constants left, before the next descriptor's
`ifdef SB_SIM
    always @(posedge clk) if (!reset && ls == L_RD && nx_v && nx_ps && l_idle && idle_q && !l_ybusy && (!busy_q || ctl_reset) && band_host_system.dm_busy) $display("SB_ERROR t=%0t a launch starts beside a kernel's store", $time);
`endif
    reg busy_q, idle_q; always @(posedge clk) begin busy_q <= r_busy; idle_q <= l_idle && !reset; end      // (the raster unit's busy is gathered from all of it: looked at a cycle later, with l_idle of that cycle; timing)
    reg f_act, f_bsy, nx_v, nx_tk, nx_last; reg [9:0] nx_thr; reg [MA-1:0] nx_b0, nx_b2, nx_b3; reg [MA-9:0] nx_p;
    assign nx_rec = nx_b2 != MA'(0) && !nx_ps;      // it writes records
    assign nx_new = nx_v && !nx_tk && !nx_ps && !c_ps;      // (its list is read while a kernel runs, not while a pass does)
    assign l_busy = (ls != L_IDLE);
    // a descriptor's word goes through registers first (timing: 130 registers take it)
    reg d_we, d_end; reg [2:0] d_k; reg [31:0] d_d; always @(posedge clk) begin d_we <= !reset && l_we && ls != L_CN && !g_on; d_end <= !reset && l_end && ls != L_CN && !g_on; d_k <= lk; d_d <= l_d; end
    wire c_we = wdone && cmd == 3'd7;           // a control register is written
    reg [2:0] c_a;                              // its number: a register of its own, for the list writes reg_addr too (a command given while a list runs could be taken for another one)
    wire [31:0] c_d = sr;
    wire [31:0] sr_n = {sr[30:0], s_mo[1]};
    assign wb_d = sr;
    assign wb_a = n[4:2] - 3'd2;       // word just finished (used a cycle after n advanced)
    assign rb_a = n[4:2] - 3'd1;       // word of the byte being sent
    wire [7:0] rb_byte = (n[1:0] == 2'd0) ? rb_q[31:24] : (n[1:0] == 2'd1) ? rb_q[23:16] :
                         (n[1:0] == 2'd2) ? rb_q[15:8] : rb_q[7:0];
    always @(posedge clk) begin
        reg_we <= 1'b0; dcr_we <= 1'b0; wb_we <= 1'b0; m_go <= 1'b0; wdone <= 1'b0; hard <= 1'b0;
        if (reset) begin
            grp <= 4'd0; ic_id <= 4'd0; pt_we <= 1'b0; sw_done <= 1'b0; g_w <= 1'b0; g_f <= 1'b0; g_k <= 3'd0; nx_g <= 4'd0; nx_ps <= 1'b0; c_ps <= 1'b0; l_gd <= 1'b0; l_pd <= 1'b0; l_n <= 12'd0; pk <= 3'd0; pc <= 5'd0;
            bc <= 3'd0; n <= 6'd0; l_cnt <= 2'd0; l_split <= 1'b0; l_c <= 2'd0; l_first <= 1'b1; ic_v <= 2'b00; reg_pend <= 1'b0; ctl_reset <= 1'b0; ctl_start <= 1'b0; dbase <= MA'('h1C0000); dbase1 <= MA'('h1D0000); dbase2 <= MA'('h1E0000); dbase3 <= MA'('h1F0000); pbase <= (MA-8)'('h1BFC); ls <= L_IDLE; n_ent <= 13'd0; l_req <= 1'b0; l_last <= 1'b0; lk <= 3'd0; l_keep <= 1'b0; mcu_run <= 1'b0; f_act <= 1'b0; f_bsy <= 1'b0; nx_v <= 1'b0; nx_tk <= 1'b0; nx_last <= 1'b0; l_go <= 1'b0;
        end else begin
            if (s_cs[1]) begin bc <= 3'd0; if (MCU == 0 || !wdone && !wb_we) n <= 6'd0; end      // (the CPU's commands count with no chip select)
            if (rise) begin
                sr <= sr_n;
                bc <= bc + 3'd1;
                if (bc == 3'd7) begin
                    n <= (n == 6'd63) ? 6'd60 : n + 6'd1;
                    if (n == 6'd0) cmd <= sr_n[2:0];
                    if (n == 6'd3) begin
                        reg_addr <= sr_n[4:0]; c_a <= sr_n[2:0]; m_addr <= sr_n[20:0];
                        if (cmd == 3'd4) begin m_go <= 1'b1; m_we <= 1'b0; end
                    end
                    if (n[1:0] == 2'd3 && n != 6'd3) wdone <= 1'b1;
                end
            end
            if (MCU != 0 && x_we) begin
                sr <= x_d; wdone <= !x_a[7]; cmd <= x_a[6] ? 3'd3 : x_a[5] ? 3'd7 : 3'd1; n <= {{1'b0, x_a[2:0]} + 4'd2, 2'b00};
                if (!x_a[6]) reg_addr <= x_a[4:0]; c_a <= x_a[2:0];
                if (x_a[7] && !x_a[2]) case (x_a[1:0])
                    2'd0, 2'd3: begin m_addr <= x_d[MA-1:0]; m_go <= x_a[0]; m_we <= 1'b0; end
                    default: ;
                endcase
            end
            if (wdone) begin
                case (cmd)
                    3'd1: begin reg_wdata <= sr; reg_pend <= 1'b1; end
                    3'd3: begin wb_we <= 1'b1; if (n == 6'd36) begin m_go <= 1'b1; m_we <= 1'b1; end end
                    default: ;
                endcase
            end
            if (c_we) case (c_a)
                3'd0: begin l_pd <= 1'b0; l_split <= 1'b0; l_keep <= 1'b0; l_first <= 1'b1; ctl_reset <= c_d[0]; ctl_start <= c_d[1]; hard <= c_d[3]; if (MCU != 0 && c_d[2]) mcu_run <= 1'b1; end
                3'd1: begin dcr_we <= 1'b1; dcr_d <= c_d[9:0]; n_ent <= c_d[28:16]; end        // (a list's: written after the reset)
                3'd2: dbase <= {c_d[MA-1:3], 3'b000};
                3'd3: dbase1 <= {c_d[MA-1:3], 3'b000};
                3'd4: dbase2 <= {c_d[MA-1:3], 3'b000};
                3'd5: dbase3 <= {c_d[MA-1:3], 3'b000};
                3'd6: pbase <= {c_d[MA-1:10], 2'b00};
                default: begin g_w <= 1'b0; grp <= 4'd0; ic_id <= 4'd0; l_pd <= 1'b0; l_n <= 12'd0; c_ps <= 1'b0; nx_ps <= 1'b0; l_cnt <= 2'd0; l_c <= 2'd0; l_addr <= c_d[MA-1:3]; f_act <= 1'b1; f_bsy <= 1'b0; nx_v <= 1'b0; nx_tk <= 1'b0; ls <= L_RD; l_keep <= 1'b0; l_first <= 1'b1; ic_v <= 2'b00; l_last <= 1'b0; ctl_reset <= 1'b1; ctl_start <= 1'b0; end
            endcase
            // the next descriptor
            l_go <= 1'b0; l_gd <= 1'b0; pt_we <= 1'b0; sw_done <= 1'b0;
            if (l_ack) l_req <= 1'b0;
            if (!f_bsy && ((f_act && !nx_v && l_c == 2'd0 && !c_gp) || (ls == L_CN && l_c != 2'd0))) begin l_req <= 1'b1; f_bsy <= 1'b1; end
            if (l_we && ls == L_CN) begin reg_we <= 1'b1; reg_addr <= (c_ps && l_c == 2'd3) ? preg(pk) : 5'd12; reg_wdata <= l_d; pk <= pk + 3'd1; end
            else if (l_we && g_on) begin
                g_k <= g_k + 3'd1; pt_i <= g_i; pt_d <= l_d; pt_f <= g_b[0] ? 2'd2 : g_k[1] ? 2'd1 : 2'd0;
                pt_we <= ls == L_GT && (g_k == 3'd7 || (g_k == 3'd1 && !g_b[0]));
            end else if (l_we) lk <= lk + 3'd1;
            if (d_we) begin
                case (d_k)
                    3'd0: begin nx_last <= d_d[0]; nx_c <= d_d[1]; nx_ps <= d_d[2]; nx_g <= d_d[11:8]; end
                    3'd1: begin nx_thr <= d_d[9:0]; nx_ent <= d_d[28:16]; nx_md <= {d_d[29], d_d[30]}; nx_h <= d_d[31]; end
                    3'd2: nx_b0 <= {d_d[MA-1:3], 3'b000};
                    3'd3: nx_b1 <= {d_d[MA-1:3], 3'b000};
                    3'd4: nx_b2 <= {d_d[MA-1:3], 3'b000};
                    3'd5: nx_b3 <= {d_d[MA-1:3], 3'b000};
                    3'd6: nx_p <= {d_d[MA-1:10], 2'b00};
                    default: nx_id <= d_d[23:20];
                endcase
            end
            if (l_end && g_on) begin f_bsy <= 1'b0; g_w <= 1'b0; g_b <= g_b + 2'd1; end
            else if (l_end && ls == L_CN) begin f_bsy <= 1'b0; l_addr <= l_addr + 1'b1; l_c <= l_c - 2'd1; end
            if (d_end) begin f_bsy <= 1'b0; l_addr <= l_addr + 1'b1; nx_v <= 1'b1; if (nx_last) f_act <= 1'b0; end
            if (nx_take) nx_tk <= 1'b1;
            case (ls)
                L_RD: if (nx_v && nx_ps) begin
                    if (l_idle && idle_q && !l_ybusy && (!busy_q || ctl_reset)) begin      // (in reset, as at the start of a list, it says busy)
                        l_split <= 1'b0; l_last <= nx_last; p_n <= {nx_h, nx_md[0], nx_md[1], nx_ent}; n_ent <= 13'd0; dbase <= nx_b0; dbase1 <= nx_b1; dbase2 <= nx_b2; dbase3 <= nx_b3; pbase <= nx_p;
                        l_keep <= ic_v[nx_p[2]] ? ic_p[nx_p[2]] == nx_p[12:3] : |ic_v;
                        ic_p[nx_p[2]] <= nx_p[12:3]; ic_v[nx_p[2]] <= 1'b1; if (ic_v[nx_p[2]] && ic_p[nx_p[2]] != nx_p[12:3]) ic_v[!nx_p[2]] <= 1'b0;
                        nx_v <= 1'b0; c_ps <= 1'b1; grp <= nx_g; ic_id <= nx_g != 4'd0 ? nx_id : 4'd0; g_at <= l_addr - 1'b1; if (nx_g != 4'd0 || grp != 4'd0) begin l_keep <= 1'b0; ic_v <= 2'b00; end      // (a group's numbers mean nothing outside of it)
                        l_pd <= 1'b0; pk <= 3'd0; pc <= 5'd0; l_c <= 2'd3; l_gd <= 1'b1; ctl_reset <= 1'b1; ctl_start <= 1'b0; ls <= L_RST;
                    end
                end else if (nx_v && nx_tk && l_ok && !(nx_rec && l_ybusy) && (PAIRED == 0 || l_cnt == l_cnt_i)) begin
                    l_split <= PAIRED != 0 && nx_ent == 13'd0;
                    l_last <= nx_last; dcr_d <= nx_thr; n_ent <= nx_ent; dbase <= nx_b0; dbase1 <= nx_b1; dbase2 <= nx_b2; dbase3 <= nx_b3; pbase <= nx_p;
                    l_keep <= ic_v[nx_p[2]] ? ic_p[nx_p[2]] == nx_p[12:3] : |ic_v;
                    ic_p[nx_p[2]] <= nx_p[12:3]; ic_v[nx_p[2]] <= 1'b1; if (ic_v[nx_p[2]] && ic_p[nx_p[2]] != nx_p[12:3]) ic_v[!nx_p[2]] <= 1'b0;
                    nx_v <= 1'b0; nx_tk <= 1'b0; ic_id <= 4'd0; l_c <= {nx_c, 1'b0}; l_go <= 1'b1; l_gd <= 1'b1; l_pd <= 1'b0; ctl_reset <= 1'b1; ctl_start <= 1'b0; ls <= L_RST;
                end
                L_RST: if (pf_idle && !l_gd) begin ctl_reset <= 1'b0; ls <= L_CN; end
                L_CN: if (l_c == 2'd0) begin ls <= c_gp ? L_GT : c_ps ? L_PS : L_REL; g_i <= 4'd0; g_b <= 2'd0; g_w <= 1'b0; g_k <= 3'd0; end
                L_GT: begin                          // the passes' numbers of pairs, tiles and tables
                    if (g_b == 2'd2) begin g_b <= 2'd0; g_i <= g_i + 4'd1; if (g_i == grp) ls <= L_PS; end
                    else if (!g_w && !f_bsy) begin l_addr <= g_at + (MA-3)'({g_i, g_b}); l_req <= 1'b1; f_bsy <= 1'b1; g_w <= 1'b1; end
                end
                L_SW: begin                          // another pass comes into the tile: its 32 words are read while the last one's pixels finish; then its program, registers and constants
                    if (!g_f) begin
                        g_r <= 6'd6; g_d <= 3'd0;
                        if (!g_w && !f_bsy) begin l_addr <= g_at + (MA-3)'({g_i, g_b}); l_req <= 1'b1; f_bsy <= 1'b1; g_w <= 1'b1; end
                        if (l_end && g_b == 2'd3) g_f <= 1'b1;
                    end else if (!g_r[5]) begin
                        if (!(&g_d[1:0])) g_d <= sw_rdy && pf_idle ? g_d + 3'd1 : 3'd0;       // (the warps are held: no instruction is asked for any more)
                        else begin
                            g_r <= g_r + 6'd1; if (g_r == 6'd6) pbase <= {gq[MA-1:10], 2'b00}; if (g_r == 6'd7) ic_id <= gq[23:20];
                            reg_we <= g_r[4] || (g_r[3] && g_r[2:0] != 3'd3 && g_r[2:0] != 3'd4 && g_r[2:0] != 3'd5 && g_r[2:0] != 3'd7); reg_addr <= g_r[4] ? 5'd12 : preg(g_r[2:0]); reg_wdata <= gq;
                        end
                    end else begin g_d <= g_d + 3'd1; if (g_d == 3'd6) begin sw_done <= 1'b1; g_f <= 1'b0; ls <= L_PS; end end
                end
                L_PS: begin                          // the frame begins, the count, go; then until its picture is written
                    if (!(&pc)) pc <= pc + 5'd1;
                    reg_addr <= 5'd1; reg_we <= pc == 5'd8 || pc == 5'd10 || pc == 5'd12; if (sw_req && !sw_done && (&pc)) begin ls <= L_SW; g_i <= sw_p; g_b <= 2'd0; g_w <= 1'b0; g_k <= 3'd0; end
                    reg_wdata <= pc == 5'd8 ? 32'd4 : pc == 5'd10 ? {p_n, 16'h0010} : 32'd8;
                    if ((&pc) && !busy_q) begin c_ps <= 1'b0; grp <= 4'd0; ic_id <= 4'd0; if (c_gp) l_addr <= g_at + (MA-3)'({5'(grp) + 5'd1, 2'b00}); l_pd <= 1'b1; l_first <= 1'b1; l_n <= l_n + 12'(grp) + 12'd1; ls <= l_last ? L_IDLE : L_RD; end      // (l_first: the picture may be read by the next kernel)
                end
                L_REL: ls <= L_THR;
                L_THR: begin dcr_we <= 1'b1; ls <= L_GO; end
                L_GO: if (!dcr_we) begin ctl_start <= 1'b1; ls <= L_RUN; end
                L_RUN: begin
                    l_first <= 1'b0;
                    if (k_done && (!l_last || l_idle)) begin l_cnt <= l_cnt + 2'd1; l_n <= l_n + 12'd1; ls <= l_last ? L_IDLE : L_RD; end      // (once a launch: a list's last one waits here until all is written, and the cores wait differently long)
                end
                default: ;
            endcase
            if (reg_pend && reg_ready && !reg_we) begin reg_we <= 1'b1; reg_pend <= 1'b0; end
            // MISO: a new byte at the falling edge after a byte's last bit
            if (fall) begin
                if (bc == 3'd0) begin
                    ob <= (cmd == 3'd2) ? {status[6:0], 1'b0} : {rb_byte[6:0], 1'b0};
                    miso <= (cmd == 3'd2) ? status[7] : rb_byte[7];
                end else begin
                    ob <= {ob[6:0], 1'b0}; miso <= ob[7];
                end
            end
        end
    end
endmodule
