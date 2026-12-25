# start in this folder: gw_sh run.tcl   (Gowin V1.9.12.04)
set here [pwd]
create_project -name prj -dir $here -pn GW5AST-LV138PG484AC1/I0 -device_version C -force
add_file -type netlist $here/net.vg
add_file -type cst $here/x.cst
add_file -type sdc $here/x138.sdc
set_option -output_base_name prj
set_option -timing_driven 1
set_option -place_option 1
set_option -gen_verilog_sim_netlist 1
set_option -gen_sdf 1
set_option -route_option 0
run pnr
