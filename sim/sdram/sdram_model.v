`timescale 1ns/1ns
// Behavioural model of a 2M x 32 SDR SDRAM (4 banks, 2048 rows, 256 columns), enough for the
// controller in src/sdram_ctrl.sv: ACTIVE, READ / WRITE (burst 8, sequential, with or without
// auto-precharge), PRECHARGE (one / all), AUTO REFRESH, LOAD MODE. CAS latency from the mode
// register. Read data leaves TAC ns after the clock edge and holds until the next one.
// Checks (counted in errors, printed): commands to a closed / busy bank, tRCD, tRP, tRC,
// refresh interval, init order. The memory is a flat array the testbench can preload.
module sdram_model #(
    parameter real TCK = 15.9,        // clock period (ns), for the timing checks
    parameter real TAC = 5.4,         // access time from the clock edge
    parameter real T_RCD = 18, parameter real T_RP = 18, parameter real T_RC = 60,
    parameter real T_RFC = 60, parameter real T_REFI = 15600,
    parameter MEMW = 21               // words: 2^MEMW (a testbench can shrink it)
) (
    input wire clk,
    input wire cke,
    input wire cs_n, input wire ras_n, input wire cas_n, input wire we_n,
    input wire [10:0] addr,
    input wire [1:0] ba,
    input wire [3:0] dqm,
    inout wire [31:0] dq
);
    reg [31:0] mem [0:(1 << MEMW) - 1];
    integer errors = 0;
    integer reads = 0, writes = 0, acts = 0, refs = 0;
    reg mode_set = 0;
    reg [2:0] cl = 3'd2;
    reg open_ [0:3];
    reg [10:0] row [0:3];
    realtime t_act [0:3];
    realtime t_pre [0:3];
    realtime t_ref = 0;
    realtime t_last_ref = 0;
    reg ap_pending [0:3];
    realtime ap_at [0:3];
    integer i;
    initial for (i = 0; i < 4; i = i + 1) begin open_[i] = 0; t_act[i] = -1000; t_pre[i] = -1000; ap_pending[i] = 0; end

    // burst state
    reg rd_act = 0, wr_act = 0;
    reg [1:0] b_ba; reg [10:0] b_row; reg [7:0] b_col; reg [2:0] b_k; reg b_ap;
    // read output pipeline: the data leaves after the edge CL - 1 after the READ's, so that it is there at edge CL (the chip in the GW2AR does so: measured on a
    // Tang Nano 20K, 2026-12-26; this model was a cycle late before, and the controller with it)
    reg [31:0] q_pipe [0:7];
    reg v_pipe [0:7];
    reg [31:0] dq_out = 0; reg dq_oe = 0;
    assign dq = dq_oe ? dq_out : 32'hzzzzzzzz;

    function [MEMW-1:0] wa(input [10:0] r, input [1:0] b, input [7:0] c);
        wa = {r, b, c};
    endfunction

    task err(input [8*64-1:0] msg);
        begin errors = errors + 1; if (errors < 20) $display("SDRAM ERROR t=%0t %0s", $time, msg); end
    endtask

    integer k;
    reg dq_z = 1;                    // nobody drove the bus at the last edge
    always @(posedge clk) begin
        // close banks whose auto-precharge finished
        for (k = 0; k < 4; k = k + 1)
            if (ap_pending[k] && $realtime >= ap_at[k]) begin ap_pending[k] = 0; open_[k] = 0; t_pre[k] = ap_at[k]; end
        // read output
        for (k = 0; k < 7; k = k + 1) begin q_pipe[k] = q_pipe[k + 1]; v_pipe[k] = v_pipe[k + 1]; end
        v_pipe[7] = 0;
        if (v_pipe[0]) begin dq_out <= #(TAC) q_pipe[0]; dq_oe <= #(TAC) 1'b1; end
        else dq_oe <= #(TAC) 1'b0;
        // burst in progress
        if (rd_act) begin
            q_pipe[cl - 1] = mem[wa(b_row, b_ba, {b_col[7:3], b_col[2:0] + b_k})];
            v_pipe[cl - 1] = 1;
            reads = reads + 1;
            b_k = b_k + 1;
            if (b_k == 0) begin
                rd_act = 0;
                if (b_ap) begin ap_pending[b_ba] = 1; ap_at[b_ba] = $realtime + T_RP; end
            end
        end
        if (wr_act) begin
            if (dqm == 4'b0000) mem[wa(b_row, b_ba, {b_col[7:3], b_col[2:0] + b_k})] = dq;
            writes = writes + 1;
            b_k = b_k + 1;
            if (b_k == 0) begin
                wr_act = 0;
                if (b_ap) begin ap_pending[b_ba] = 1; ap_at[b_ba] = $realtime + 2 * TCK + T_RP; end
            end
        end
        if (cke && !cs_n) begin
            case ({ras_n, cas_n, we_n})
                3'b011: begin // ACTIVE
                    acts = acts + 1;
                    if (!mode_set) err("ACT before mode set");
                    if (open_[ba] || ap_pending[ba]) err("ACT to an open bank");
                    if ($realtime - t_pre[ba] < T_RP - 0.1) err("tRP");
                    if ($realtime - t_act[ba] < T_RC - 0.1) err("tRC");
                    open_[ba] = 1; row[ba] = addr; t_act[ba] = $realtime;
                end
                3'b101, 3'b100: begin // READ / WRITE
                    if (!open_[ba] || ap_pending[ba]) err("RD/WR to a closed bank");
                    if ($realtime - t_act[ba] < T_RCD - 0.1) err("tRCD");
                    if (rd_act || wr_act) begin
                        // a new burst cuts the old one (seamless bursts are the normal case)
                        if (b_k != 0) err("burst interrupted");
                    end
                    b_ba = ba; b_row = row[ba]; b_col = addr[7:0]; b_k = 0; b_ap = addr[10];
                    if (we_n) begin
                        rd_act = 1; wr_act = 0;
                        q_pipe[cl - 1] = mem[wa(b_row, b_ba, b_col)];
                        v_pipe[cl - 1] = 1;
                        reads = reads + 1;
                        b_k = 1;
                    end else begin
                        if (dq_z) err("the bus is not driven a cycle before the first word written");   // (the pads turn on slowly)
                        wr_act = 1; rd_act = 0;
                        if (dqm == 4'b0000) mem[wa(b_row, b_ba, b_col)] = dq;
                        writes = writes + 1;
                        b_k = 1;
                    end
                end
                3'b010: begin // PRECHARGE
                    for (k = 0; k < 4; k = k + 1)
                        if (addr[10] || ba == k) begin open_[k] = 0; t_pre[k] = $realtime; end
                end
                3'b001: begin // AUTO REFRESH
                    refs = refs + 1;
                    for (k = 0; k < 4; k = k + 1) if (open_[k] || ap_pending[k]) err("REF with a bank open");
                    if (mode_set && $realtime - t_last_ref > T_REFI) err("refresh interval");
                    t_last_ref = $realtime;
                    for (k = 0; k < 4; k = k + 1) t_act[k] = $realtime + T_RFC - T_RC;  // next ACT after tRFC
                end
                3'b000: begin // LOAD MODE
                    if (addr[2:0] != 3'b011) err("burst length is not 8");
                    cl = addr[6:4];
                    mode_set = 1;
                    t_last_ref = $realtime;
                end
                default: ;
            endcase
        end
`ifdef VERILATOR
        dq_z = 0;                    // (it takes z for 0: only Icarus checks this, sim/sdram/tb_sdram.v)
`else
        dq_z = dq[0] === 1'bz;
`endif
    end
endmodule
