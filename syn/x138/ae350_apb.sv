// The chip's RISC-V (AE350_SOC, its extended APB bus) as the CPU that gives the commands, in place of mcu/rv_pipe.sv: the same io_* side.
// APB_CLK is to be the GPU's clock. A write ends in the cycle io_ready takes it; a read gets io_q in the cycle after that (rv_pipe.sv's rule); it is kept a cycle, the chip's corner is far away.
module ae350_apb (
    input  wire        clk, reset,
    input  wire        psel, penable, pwrite,
    input  wire [31:0] paddr, pwdata,
    output wire [31:0] prdata,
    output wire        pready,
    output wire        io_we, io_re,
    output wire [9:0]  io_a,
    output wire [31:0] io_d,
    input  wire [31:0] io_q,
    input  wire        io_ready
);
    reg got, here; reg [31:0] q;                // the read was taken: its data comes now; it is in q
    wire acc = psel && penable;
    assign io_we = acc && pwrite, io_re = acc && !pwrite && !got && !here, io_a = psel ? paddr[9:0] : 10'd0, io_d = pwdata;
    assign pready = pwrite ? io_ready : here, prdata = q;
    always @(posedge clk) begin got <= !reset && io_re && io_ready; here <= !reset && got; q <= io_q; end
endmodule
