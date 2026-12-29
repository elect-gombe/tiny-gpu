// fpga_console138k.sv. No SDRAM pin timing yet (the 16-bit controller is still to be made)
create_clock -name clk50 -period 20 -waveform {0 10} [get_ports {clk}]
create_generated_clock -name clk_ser -source [get_ports {clk}] -master_clock clk50 -divide_by 40 -multiply_by 101 [get_pins {pll/CLKOUT0}]
create_generated_clock -name clk_gpu -source [get_ports {clk}] -master_clock clk50 -divide_by 80 -multiply_by 101 [get_pins {pll/CLKOUT1}]
create_generated_clock -name clk_pix -source [get_pins {pll/CLKOUT0}] -master_clock clk_ser -divide_by 5 [get_pins {div/CLKOUT}]
set_clock_groups -asynchronous -group [get_clocks {clk_gpu}] -group [get_clocks {clk_ser clk_pix}]
set_false_path -from [get_clocks {clk_pix}] -fall_to [get_clocks {clk_ser}]
report_timing -setup -from_clock [get_clocks {clk_gpu}] -to_clock [get_clocks {clk_gpu}] -max_paths 100 -max_common_paths 1
