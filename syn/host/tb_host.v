`timescale 1ns/1ns
// band_system (SPI host version) as the host drives it: replays cmds.txt over SPI (mode 0,
// SCLK = clk / 8): register writes as REG frames, "w" / "i" as STATUS polls, the TEXDATA
// stream as MEMWR bursts straight into SDRAM at the TEXADDR address, the shader through PROG.
// Then reads back 8 frame words with MEMRD + RDBUF and dumps the frame from the SDRAM model
// into fb.hex.
module tb;
    parameter integer FBW = 320, NPIX = 320 * 240;
    reg clk = 0; reg rst = 1;
    always #5 clk = ~clk;
    reg sclk = 0, mosi = 0, cs_n = 1; wire miso;
    wire sd_cke, sd_cs_n, sd_ras_n, sd_cas_n, sd_we_n; wire [10:0] sd_addr; wire [1:0] sd_ba; wire [3:0] sd_dqm;
    wire [31:0] dq_o, dq; wire dq_oe;
    assign dq = dq_oe ? dq_o : 32'hzzzzzzzz;
    wire led_done, led_x; wire [15:0] fb_d;
    band_host_system sys (.clk(clk), .btn_reset(rst), .led_done(led_done), .led_x(led_x),
        .spi_sclk(sclk), .spi_mosi(mosi), .spi_cs_n(cs_n), .spi_miso(miso),
        .pclk(clk), .preset(rst), .fb_x(10'd0), .fb_y(10'd0), .row_start(1'b0), .frame_start(1'b0), .fb_d(fb_d),
        .sd_cke(sd_cke), .sd_cs_n(sd_cs_n), .sd_ras_n(sd_ras_n), .sd_cas_n(sd_cas_n), .sd_we_n(sd_we_n),
        .sd_addr(sd_addr), .sd_ba(sd_ba), .sd_dqm(sd_dqm), .sd_dq_out(dq_o), .sd_dq_oe(dq_oe), .sd_dq_in(dq));
    sdram_model #(.MEMW(21), .TCK(10), .TAC(2.0)) mem (.clk(~clk), .cke(sd_cke), .cs_n(sd_cs_n), .ras_n(sd_ras_n),
        .cas_n(sd_cas_n), .we_n(sd_we_n), .addr(sd_addr), .ba(sd_ba), .dqm(sd_dqm), .dq(dq));

    task xfer(input [7:0] o, output [7:0] i);
        integer b;
        begin
            for (b = 7; b >= 0; b = b - 1) begin
                mosi = o[b]; #40 sclk = 1; i[b] = miso; #40 sclk = 0;
            end
        end
    endtask
    reg [7:0] rx; reg [31:0] rw;
    task frame_begin(input [7:0] c, input [23:0] a);
        begin cs_n = 0; #40; xfer(c, rx); xfer(a[23:16], rx); xfer(a[15:8], rx); xfer(a[7:0], rx); end
    endtask
    task frame_end; begin #40 cs_n = 1; #80; end endtask
    task word(input [31:0] w);
        begin xfer(w[31:24], rx); xfer(w[23:16], rx); xfer(w[15:8], rx); xfer(w[7:0], rx); end
    endtask
    task rword; begin xfer(0, rw[31:24]); xfer(0, rw[23:16]); xfer(0, rw[15:8]); xfer(0, rw[7:0]); end endtask
    reg [7:0] st;
    task status; begin cs_n = 0; #40; xfer(8'h02, rx); xfer(0, st); frame_end; end endtask
    task reg_wr(input [4:0] a, input [31:0] d);
        begin frame_begin(8'h01, {19'd0, a}); word(d); frame_end; status; while (st[3]) status; end
    endtask
    reg [31:0] tbuf [0:7]; integer tn; reg [20:0] taddr;
    task tex_flush;
        integer k;
        begin
            if (tn) begin
                while (tn < 8) begin tbuf[tn] = 0; tn = tn + 1; end
                status; while (st[4]) status;
                frame_begin(8'h03, {3'd0, taddr}); for (k = 0; k < 8; k = k + 1) word(tbuf[k]); frame_end;
                taddr = taddr + 8; tn = 0;
            end
        end
    endtask

    integer f, r, i, k, t0, nreg, nmem;
    reg [8*8-1:0] tok; reg [31:0] a, d;
    reg [31:0] prog [0:255]; integer np;
    integer cycles = 0;
    always @(posedge clk) cycles = cycles + 1;
    initial begin
        for (i = 0; i < 256; i = i + 1) prog[i] = 32'hxxxxxxxx;
        $readmemh("prog.hex", prog);
        repeat (20) @(posedge clk); #1 rst = 0;
        repeat (200) @(posedge clk);
        // shader: hold the GPU in reset, write the program, release
        frame_begin(8'h07, 24'd0); word(32'd1); frame_end;
        frame_begin(8'h06, 24'd0);
        for (np = 0; np < 256 && prog[np] !== 32'hxxxxxxxx; np = np + 1) word(prog[np]);
        frame_end;
        frame_begin(8'h07, 24'd0); word(32'd0); frame_end;
        $display("PROG words=%0d", np);
        tn = 0; taddr = 0; nreg = 0; nmem = 0;
        f = $fopen("cmds.txt", "r");
        while (!$feof(f)) begin
            r = $fscanf(f, "%s", tok);
            if (r == 1) begin
                if (tok == "w") begin tex_flush; status; while (st[0]) status; end
                else if (tok == "i") begin tex_flush; status; while (st[1] || st[4]) status; end
                else if (tok == "c") begin r = $fscanf(f, "%d", a); $display("MARK cycle=%0d tag=%0d", cycles, a); end
                else begin
                    r = $sscanf(tok, "%h", a); r = $fscanf(f, "%h", d);
                    if (a == 32'h16) begin tbuf[tn] = d; tn = tn + 1; if (tn == 8) begin tex_flush; nmem = nmem + 1; end end
                    else begin
                        tex_flush;
                        if (a == 32'h15) taddr = d[20:0];
                        reg_wr(a[4:0], d); nreg = nreg + 1;
                    end
                end
            end
        end
        $fclose(f);
        $display("RESULT cycles=%0d reg_writes=%0d tex_bursts=%0d", cycles, nreg, nmem);
        // read back 8 words of frame row 100 over SPI and compare with the model memory
        frame_begin(8'h04, 24'd100 * 256 + 24'd80); frame_end;
        status; while (st[4]) status;
        cs_n = 0; #40; xfer(8'h05, rx); xfer(0, rx); xfer(0, rx); xfer(0, rx);
        k = 0;
        for (i = 0; i < 8; i = i + 1) begin rword; if (rw !== mem.mem[100 * 256 + 80 + i]) k = k + 1; end
        frame_end;
        $display("RDBUF mismatches=%0d (last word %h)", k, rw);
        f = $fopen("fb.hex", "w");
        for (i = 0; i < NPIX; i = i + 1) begin
            d = mem.mem[(i / FBW) * 256 + (i % FBW) / 2];
            $fdisplay(f, "%h", (i % 2) ? d[31:16] : d[15:0]);
        end
        $fclose(f);
        $finish;
    end
    initial begin #400000000; $display("TIMEOUT"); $finish; end
endmodule
