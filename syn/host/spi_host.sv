`default_nettype none
// SPI SLAVE HOST PORT (mode 0, MSB first) for band_system: SCLK, MOSI and CS_n are
// oversampled in clk (no extra clock domain), so SCLK must stay <= clk / 8 (7.8 MHz at 63 MHz).
// A frame is one CS_n-low period: byte 0 command, bytes 1..3 a 24-bit argument A (big endian),
// then 32-bit data words (big endian) from byte 4 on.
//   01 REG    A[4:0] register; each data word is written to it (host registers of raster.sv),
//             a word waits for reg_ready (status bit 3 shows a write still pending)
//   02 STATUS MISO bytes 1.. : status byte {2'b0, done, mem_busy, reg_pend, reg_ready, busy, scan_busy}
//   03 MEMWR  A[20:0] SDRAM word address (multiple of 8); exactly 8 data words, then one SDRAM
//             burst write is started (status mem_busy until done)
//   04 MEMRD  A[20:0]: one 8-word SDRAM burst read into the read buffer (mem_busy until done)
//   05 RDBUF  MISO bytes 4..35: the 8 words of the read buffer (bytes 1..3 are don't care)
//   (06 PROG is gone: the program is in SDRAM at pbase, written with MEMWR, see CTRL A = 6)
//   07 CTRL   A[0] = 0: data word bit 0 holds the GPU in reset, bit 1 is the compute start
//             (level, gpu.start; done is status bit 5; reset the GPU to run the next kernel)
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
//             other without the host; done (status bit 5) shows after the last one. Words: 0 bit 0: the last one,
//             1 {entries of the list (0: unknown), thread count}, 2..5 base .. base3, 6 program base, 7 unused. Each one resets the GPU
//             (clears the instruction cache) and starts the kernel. Do not write CTRL 0..6 until it is done.
`ifdef TG_BIG
module spi_host (
`else
module spi_host #(parameter MCU = 0, parameter SREC = 0) (
`endif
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
    output reg m_go, output reg m_we, output reg [20:0] m_addr,
    output reg ctl_reset,
    output reg ctl_start,
    output reg dcr_we, output reg [9:0] dcr_d,
    output reg [12:0] n_ent,           // entries of the launch's list (0: not told)
`ifndef TG_BIG
    output reg hin,                    // SREC = 2: a pair's input has 8 words (dmem_sd)
    output reg rec4,                   // its records have four slots (dmem_sd)
`endif
    output reg [20:0] dbase,
    output reg [20:0] dbase1,
    output reg [20:0] dbase2,
    output reg [20:0] dbase3,
    output reg [12:0] pbase,           // program base bits 20:8
    // launch list: a read of 8 words at l_addr (l_req until l_ack); words on l_we / l_d
    output reg l_req, output reg [17:0] l_addr, input wire l_ack,
    input wire l_we, input wire [31:0] l_d, input wire l_end,
`ifndef TG_BIG
    // commands of the CPU on the chip (mcu/rv_min.sv), in the place of an SPI frame (the SPI is idle then): 0 .. 31 a raster register, 32 .. 39 CTRL 0 .. 7,
    // 64 .. 71 a word of the buffer, the last one writes it to the SDRAM, at the address that 128 has set; the board's SPI flash: 129 its CS, 130 sends 32 bits and
    // receives 32 (clk / 2; sr is the shift register, f_busy meanwhile);
    // 138 sends (and receives, in the lowest byte) only 8 bits, the highest byte: the flash takes "write enable" only so;
    // 131 reads 8 words at its address into the buffer
    output wire f_sck, output wire f_mosi, output reg f_cs_n, input wire f_miso, output wire f_busy, output wire [31:0] f_q,
    // the SD card (SPI mode) on the flash's shift register. 129's bits: 0 the flash's CS, 1 the card selected, and for a slow start by the program 2 the
    // card's clock, 3 the program drives MOSI, 4 with this bit
    output wire sd_clk, output wire sd_mosi, output wire sd_cs_n, input wire sd_miso,
    output reg mcu_run,                // set by CTRL 0 bit 2, with MCU = 2 from the start (from then on the SPI is to be left alone)
    input wire x_we, input wire [7:0] x_a, input wire [31:0] x_d,
`endif
    input wire k_done,                 // the kernel (and its write-back) is done
    output wire l_busy
);
    reg [2:0] s_ck; reg [1:0] s_cs, s_mo;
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
`ifdef TG_BIG
    localparam L_IDLE = 3'd0, L_RD = 3'd1, L_REL = 3'd2, L_THR = 3'd3, L_GO = 3'd4, L_RUN = 3'd5;
    reg [2:0] ls; reg [2:0] lk; reg l_last;
    assign l_busy = (ls != L_IDLE);
    wire c_we = l_we || (wdone && cmd == 3'd7);           // a control register is written
`else
    localparam L_IDLE = 3'd0, L_RD = 3'd1, L_REL = 3'd2, L_THR = 3'd3, L_GO = 3'd4, L_RUN = 3'd5, L_CN = 3'd6;
    reg [2:0] ls; reg [2:0] lk; reg l_last; reg [1:0] l_c;      // (l_c: reads of 8 constants left)
    assign l_busy = (ls != L_IDLE);
    wire l_k = l_we && ls == L_CN;                        // a constant
    wire c_we = (l_we && !l_k) || (wdone && cmd == 3'd7);           // a control register is written
`endif
    wire [2:0] c_a = l_we ? lk : reg_addr[2:0];
    wire [31:0] c_d = l_we ? l_d : sr;
    wire [31:0] sr_n = {sr[30:0], s_mo[1]};
`ifndef TG_BIG
    reg [6:0] fc;                      // half bits of the flash to go; its data is taken when the clock falls, a whole bit after the flash was told to send it
    assign f_sck = fc[0], f_mosi = sr[31], f_busy = fc != 7'd0, f_q = sr;
    reg sd_sel, sd_ck1, sd_man, sd_bit;
    assign sd_cs_n = !sd_sel, sd_clk = (sd_sel & fc[0]) | sd_ck1, sd_mosi = sd_man ? sd_bit : sr[31];
    wire f_in = sd_sel ? sd_miso : f_miso;
`endif
    assign wb_d = sr;
    assign wb_a = n[4:2] - 3'd2;       // word just finished (used a cycle after n advanced)
    assign rb_a = n[4:2] - 3'd1;       // word of the byte being sent
    wire [7:0] rb_byte = (n[1:0] == 2'd0) ? rb_q[31:24] : (n[1:0] == 2'd1) ? rb_q[23:16] :
                         (n[1:0] == 2'd2) ? rb_q[15:8] : rb_q[7:0];
    always @(posedge clk) begin
        reg_we <= 1'b0; dcr_we <= 1'b0; wb_we <= 1'b0; m_go <= 1'b0; wdone <= 1'b0;
        if (reset) begin
`ifdef TG_BIG
            bc <= 3'd0; n <= 6'd0; reg_pend <= 1'b0; ctl_reset <= 1'b0; ctl_start <= 1'b0; dbase <= 21'h1C0000; dbase1 <= 21'h1D0000; dbase2 <= 21'h1E0000; dbase3 <= 21'h1F0000; pbase <= 13'h1BFC; ls <= L_IDLE; n_ent <= 13'd0; l_req <= 1'b0; l_last <= 1'b0; lk <= 3'd0;
        end else begin
            if (s_cs[1]) begin bc <= 3'd0; n <= 6'd0; end
`else
            bc <= 3'd0; n <= 6'd0; mcu_run <= MCU == 2; fc <= 7'd0; f_cs_n <= 1'b1; sd_sel <= 1'b0; sd_ck1 <= 1'b0; sd_man <= 1'b0; sd_bit <= 1'b1; reg_pend <= 1'b0; ctl_reset <= 1'b0; ctl_start <= 1'b0; dbase <= 21'h1C0000; dbase1 <= 21'h1D0000; dbase2 <= 21'h1E0000; dbase3 <= 21'h1F0000; pbase <= 13'h1BFC; ls <= L_IDLE; n_ent <= 13'd0; rec4 <= 1'b0; l_req <= 1'b0; l_last <= 1'b0; lk <= 3'd0;
        end else begin
            if (s_cs[1]) begin bc <= 3'd0; if (!wdone && !wb_we) n <= 6'd0; end
`endif
            if (rise) begin
                sr <= sr_n;
                bc <= bc + 3'd1;
                if (bc == 3'd7) begin
                    n <= (n == 6'd63) ? 6'd60 : n + 6'd1;
                    if (n == 6'd0) cmd <= sr_n[2:0];
                    if (n == 6'd3) begin
                        reg_addr <= sr_n[4:0]; m_addr <= sr_n[20:0];
                        if (cmd == 3'd4) begin m_go <= 1'b1; m_we <= 1'b0; end
                    end
                    if (n[1:0] == 2'd3 && n != 6'd3) wdone <= 1'b1;
                end
            end
`ifdef TG_BIG
            if (wdone) begin
                case (cmd)
                    3'd1: begin reg_wdata <= sr; reg_pend <= 1'b1; end
`else
            if (f_busy) fc <= fc - 7'd1;
            if (fc[0]) sr <= {sr[30:0], f_in};
            if (x_we) begin
                sr <= x_d; wdone <= !x_a[7]; cmd <= x_a[6] ? 3'd3 : x_a[5] ? 3'd7 : 3'd1; n <= {{1'b0, x_a[2:0]} + 4'd2, 2'b00};
                if (!x_a[6]) reg_addr <= x_a[4:0];
                if (x_a[7] && !x_a[2]) case (x_a[1:0])
                    2'd1: begin f_cs_n <= x_d[0]; sd_sel <= x_d[1]; sd_ck1 <= x_d[2]; sd_man <= x_d[3]; sd_bit <= x_d[4]; end
                    2'd2: fc <= {!x_a[3], 1'b0, x_a[3], 4'd0};      // 64 half bits; at 138 only 16
                    default: begin m_addr <= x_d[20:0]; m_go <= x_a[0]; m_we <= 1'b0; end
                endcase
            end
            if (wdone) begin
                case (cmd)
                    3'd1: begin reg_wdata <= c_d; reg_pend <= 1'b1; end
`endif
                    3'd3: begin wb_we <= 1'b1; if (n == 6'd36) begin m_go <= 1'b1; m_we <= 1'b1; end end
                    default: ;
                endcase
            end
            if (c_we) case (c_a)
`ifdef TG_BIG
                3'd0: if (l_we) l_last <= c_d[0]; else begin ctl_reset <= c_d[0]; ctl_start <= c_d[1]; end
                3'd1: begin dcr_we <= !l_we; dcr_d <= c_d[9:0]; n_ent <= c_d[28:16]; end        // (a list's: written after the reset)
`else
                3'd0: if (l_we) begin l_last <= c_d[0]; l_c <= {c_d[1], 1'b0}; end else begin ctl_reset <= c_d[0]; ctl_start <= c_d[1]; if (c_d[2]) mcu_run <= 1'b1; end
                3'd1: begin dcr_we <= !l_we; dcr_d <= c_d[9:0]; n_ent <= c_d[28:16]; rec4 <= c_d[29]; hin <= SREC >= 2 && c_d[30]; end        // (a list's: written after the reset)
`endif
                3'd2: dbase <= {c_d[20:3], 3'b000};
                3'd3: dbase1 <= {c_d[20:3], 3'b000};
                3'd4: dbase2 <= {c_d[20:3], 3'b000};
                3'd5: dbase3 <= {c_d[20:3], 3'b000};
                3'd6: pbase <= {c_d[20:10], 2'b00};
                default: if (!l_we) begin l_addr <= c_d[20:3]; ls <= L_RD; l_req <= 1'b1; ctl_reset <= 1'b1; ctl_start <= 1'b0; end
            endcase
            if (l_ack) l_req <= 1'b0;
            if (l_we) lk <= lk + 3'd1;
            case (ls)
                L_RD: if (l_end) begin ls <= L_REL; ctl_reset <= 1'b0; end
`ifdef TG_BIG
                L_REL: ls <= L_THR;
`else
                L_REL: if (l_c != 2'd0) begin l_c <= l_c - 2'd1; l_addr <= l_addr + 18'd1; l_req <= 1'b1; ls <= L_CN; end else ls <= L_THR;
                L_CN: if (l_end) ls <= L_REL;
`endif
                L_THR: begin dcr_we <= 1'b1; ls <= L_GO; end
                L_GO: begin if (dcr_we) ls <= L_GO; else begin ctl_start <= 1'b1; ls <= L_RUN; end end
                L_RUN: if (k_done) begin
                    if (l_last) ls <= L_IDLE;
                    else begin l_addr <= l_addr + 18'd1; ls <= L_RD; l_req <= 1'b1; ctl_reset <= 1'b1; ctl_start <= 1'b0; end
                end
                default: ;
            endcase
            if (reg_pend && reg_ready && !reg_we) begin reg_we <= 1'b1; reg_pend <= 1'b0; end
`ifndef TG_BIG
            if (l_k) begin reg_we <= 1'b1; reg_addr <= 5'd12; reg_wdata <= c_d; end
`endif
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
