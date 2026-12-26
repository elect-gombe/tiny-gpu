# start in this folder: gw_sh run.tcl   (Gowin V1.9.12.04)
set here [pwd]
create_project -name prj -dir $here -pn GW2AR-LV18QN88C8/I7 -device_version C -force
add_file -type netlist $here/net.vg
add_file -type cst $here/x.cst
add_file -type sdc $here/x.sdc
set_option -output_base_name prj
set_option -timing_driven 1
set_option -place_option 1
set_option -route_option 2
set_option -use_sspi_as_gpio 1
set_option -use_mspi_as_gpio 1
run pnr
