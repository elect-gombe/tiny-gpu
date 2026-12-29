// Clocks of syn/host/fpga_band_host.sv for Gowin's own tool (HALF=0: GPU and SDRAM at 63 MHz)
create_clock -name clk27 -period 37.037 -waveform {0 18.518} [get_ports {clk}]
create_generated_clock -name clk_ser -source [get_ports {clk}] -master_clock clk27 -divide_by 3 -multiply_by 14 [get_pins {pll/CLKOUT}]
create_generated_clock -name clk_gpu -source [get_ports {clk}] -master_clock clk27 -divide_by 3 -multiply_by 7 [get_pins {pll/CLKOUTD}]
create_generated_clock -name clk_pix -source [get_pins {pll/CLKOUT}] -master_clock clk_ser -divide_by 5 [get_pins {div/CLKOUT}]
set_clock_latency -source -late 5.329 [get_clocks {clk_pix}]
set_clock_latency -source -early 3.583 [get_clocks {clk_pix}]
// the two sides meet only at the scan-out's line buffers and through synchronisers
// SDRAM pins (the die inside the GW2AR; typical figures of a 166 MHz 64 Mbit part, not from Gowin: access 6.0 ns at
// CAS latency 2, output hold 2.5 ns, input setup 1.5 ns and hold 1.0 ns). Its clock leaves a flip-flop on CLKOUTP
// (2.480 ns) and rises at the pin 8.667 ns after clk_gpu's source: clock tree 2.271, clock to output 0.232, buffer 3.684 (slow corner; the
// tool takes a clock defined on a port as ideal, so the figure is written here).
create_generated_clock -name clk_sdp -source [get_ports {clk}] -master_clock clk27 -divide_by 3 -multiply_by 14 -phase 112.5 [get_pins {pll/CLKOUTP}]
create_generated_clock -name clk_sd -source [get_pins {pll/CLKOUTD}] -master_clock clk_gpu -offset 13.996 [get_ports {O_sdram_clk}]
set_output_delay -clock clk_sd -max 1.5 [get_ports {O_sdram_cs_n O_sdram_ras_n O_sdram_cas_n O_sdram_wen_n O_sdram_addr[*] O_sdram_ba[*] O_sdram_dqm[*] IO_sdram_dq[*]}]
set_output_delay -clock clk_sd -min -1.0 [get_ports {O_sdram_cs_n O_sdram_ras_n O_sdram_cas_n O_sdram_wen_n O_sdram_addr[*] O_sdram_ba[*] O_sdram_dqm[*] IO_sdram_dq[*]}]
set_input_delay -clock clk_sd -max 6.0 [get_ports {IO_sdram_dq[*]}]
set_input_delay -clock clk_sd -min 2.5 [get_ports {IO_sdram_dq[*]}]
set_false_path -from [get_clocks {clk_gpu clk_sd clk_sdp}] -to [get_clocks {clk_pix}]
set_false_path -from [get_clocks {clk_pix}] -to [get_clocks {clk_gpu clk_sd clk_sdp}]
// RF2X: the register files run on clk_ser, twice clk_gpu. What goes to or from the logic on clk_gpu is taken / changes at the shared edge only
set_multicycle_path -setup -end 2 -from [get_clocks {clk_gpu}] -to [get_clocks {clk_ser}]
set_multicycle_path -hold -end 1 -from [get_clocks {clk_gpu}] -to [get_clocks {clk_ser}]
set_multicycle_path -setup -start 2 -from [get_clocks {clk_ser}] -to [get_clocks {clk_gpu}]
set_multicycle_path -hold -start 1 -from [get_clocks {clk_ser}] -to [get_clocks {clk_gpu}]
// The serialisers' reset: their word counters leave reset at a rising edge of the serial clock (checked). At a falling edge only the
// output register does, while the word in front of it is still 0: no need to arrive half a serial clock after clk_pix.
set_false_path -from [get_clocks {clk_pix}] -fall_to [get_clocks {clk_ser}]
// The TMDS table (video_dvi.sv, TAB = 2) reads two and four cycles of clk_ser after clk_pix; its outputs, and blue's register, change two cycles after clk_pix at the earliest
set_multicycle_path -setup -end 2 -from [get_clocks {clk_pix}] -to [get_pins {vid/tab3.t/r/ADA[*] vid/tab3.t/r/ADB[*]}]
set_multicycle_path -hold -end 1 -from [get_clocks {clk_pix}] -to [get_pins {vid/tab3.t/r/ADA[*] vid/tab3.t/r/ADB[*]}]
set_multicycle_path -hold -start 1 -from [get_clocks {clk_ser}] -to [get_clocks {clk_pix}]
// The constants (rf_u2x.sv, cmem_2r): the address has the whole cycle of clk_gpu up to the shared edge
set_multicycle_path -setup -end 2 -from [get_clocks {clk_gpu}] -to [get_pins {sys/gpu_instance/cores[0].rast.raster_instance/cmem2.m/cmem2x_r/ADB[*]}]
set_multicycle_path -hold -end 1 -from [get_clocks {clk_gpu}] -to [get_pins {sys/gpu_instance/cores[0].rast.raster_instance/cmem2.m/cmem2x_r/ADB[*]}]
// (but cmem2x_a's is taken at the edge between)
set_multicycle_path -setup -end 1 -from [get_regs {sys/gpu_instance/cores[0].rast.raster_instance/cmem2.m/cmem2x_a_*}] -to [get_pins {sys/gpu_instance/cores[0].rast.raster_instance/cmem2.m/cmem2x_r/ADB[*]}]
set_multicycle_path -hold -end 0 -from [get_regs {sys/gpu_instance/cores[0].rast.raster_instance/cmem2.m/cmem2x_a_*}] -to [get_pins {sys/gpu_instance/cores[0].rast.raster_instance/cmem2.m/cmem2x_r/ADB[*]}]
// 1.2 ns are kept in reserve: the report gives every register the same clock arrival and takes nothing off for it. One routing without this reserve, run faster and faster on a Tang Nano 20K,
// made its first errors where the report still had 0.3 to 0.7 ns left. A violation of less than 1.2 ns is one of the reserve, not of the clock. (Not against data on the clock network: local20.py.)
set_clock_uncertainty 1.2 -setup -from [get_clocks {clk_gpu}] -to [get_clocks {clk_gpu}]
set_clock_uncertainty 1.2 -setup -from [get_clocks {clk_gpu}] -to [get_clocks {clk_ser}]
set_clock_uncertainty 1.2 -setup -from [get_clocks {clk_ser}] -to [get_clocks {clk_gpu}]
set_clock_uncertainty 1.2 -setup -from [get_clocks {clk_ser}] -to [get_clocks {clk_ser}]
report_timing -setup -from_clock [get_clocks {clk_gpu}] -to_clock [get_clocks {clk_gpu}] -max_paths 3000 -max_common_paths 1
report_timing -setup -from_clock [get_clocks {clk_gpu}] -to_clock [get_clocks {clk_sd}] -max_paths 10 -max_common_paths 1
report_timing -setup -from_clock [get_clocks {clk_sd}] -to_clock [get_clocks {clk_gpu}] -max_paths 10 -max_common_paths 1
report_timing -hold -from_clock [get_clocks {clk_gpu}] -to_clock [get_clocks {clk_sd}] -max_paths 10 -max_common_paths 1
report_timing -hold -from_clock [get_clocks {clk_sd}] -to_clock [get_clocks {clk_gpu}] -max_paths 10 -max_common_paths 1
report_timing -hold -from_clock [get_clocks {clk_gpu}] -to_clock [get_clocks {clk_gpu}] -max_paths 25 -max_common_paths 1
report_timing -setup -from_clock [get_clocks {clk_pix}] -to_clock [get_clocks {clk_pix}] -max_paths 10 -max_common_paths 1
report_timing -setup -from_clock [get_clocks {clk_pix}] -to_clock [get_clocks {clk_ser}] -max_paths 10 -max_common_paths 1
report_timing -setup -from_clock [get_clocks {clk_gpu}] -to_clock [get_clocks {clk_sdp}] -max_paths 10 -max_common_paths 1
report_timing -setup -from_clock [get_clocks {clk_gpu}] -to_clock [get_clocks {clk_ser}] -max_paths 50 -max_common_paths 1
report_timing -setup -from_clock [get_clocks {clk_ser}] -to_clock [get_clocks {clk_gpu}] -max_paths 400 -max_common_paths 1
report_timing -setup -from_clock [get_clocks {clk_ser}] -to_clock [get_clocks {clk_ser}] -max_paths 30 -max_common_paths 1
report_timing -hold -from_clock [get_clocks {clk_gpu}] -to_clock [get_clocks {clk_ser}] -max_paths 10 -max_common_paths 1
report_timing -hold -from_clock [get_clocks {clk_ser}] -to_clock [get_clocks {clk_gpu}] -max_paths 10 -max_common_paths 1
report_timing -setup -from [get_pins {sys/gpu_instance/cores[0].wide.core_instance/frf.tg_s0/Q}] -max_paths 10 -max_common_paths 1
report_min_pulse_width -nworst 20 -detail
