// The chip's RISC-V (AE350_SOC, its extended APB bus) as the CPU that gives the commands, in place of mcu/rv_pipe.sv: the same io_* side.
// APB_CLK is to be the GPU's clock. A write ends in the cycle after io_ready takes it (timing: the answer to the CPU comes from registers only); a read gets io_q in the cycle after that (rv_pipe.sv's rule); it is kept a cycle, the chip's corner is far away.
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
    reg got, here, done; reg [31:0] q;                // the read was taken: its data comes now; it is in q
    // what the bus gives is taken in registers first, the access starts a cycle later: the CPU's pins are in the chip's corner, and the word went on from there to all of the host's registers (timing)
    reg w_on, r_on; reg [9:0] a_q; reg [31:0] d_q; wire acc = psel && penable;
    always @(posedge clk) begin a_q <= paddr[9:0]; d_q <= pwdata; w_on <= !reset && acc && pwrite && !(w_on && io_ready) && !done; done <= !reset && w_on && io_ready; r_on <= !reset && acc && !pwrite && !here; end
    assign io_we = w_on, io_re = r_on && !got && !here, io_a = a_q, io_d = d_q;
    assign pready = done || here, prdata = q;
    always @(posedge clk) begin got <= !reset && io_re && io_ready; here <= !reset && got; q <= io_q; end
endmodule
