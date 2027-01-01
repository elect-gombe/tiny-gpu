# gw.sh OUT CST NETLISTDIR [ROUTE] : Gowin on the one-core circuit, GPU goal 16 ns
cd "$(dirname "$0")"; o=gw/$1; mkdir -p $o; cp $3/net.vg $3/x.sdc $3/run.tcl $o/; cp $2 $o/x.cst; [ -n "$4" ] && sed -i "s/route_option 0/route_option $4/" $o/run.tcl
cd $o; /c/Gowin/Gowin_V1.9.12.04_x64/IDE/bin/gw_sh.exe run.tcl > run.log 2> run.err
echo "== $1"; grep -E '^ERROR' run.log | cut -c1-200 | head -8; grep -c "can't be placed" run.log; grep "can't be placed" run.log | grep -v '"*ddr/' | cut -c1-160 | head; grep -E 'Logic  |CLS  |BSRAM  ' prj/impl/pnr/*.rpt.txt; sed 's/<[^>]*>/ /g; s/&nbsp;*/ /g' prj/impl/pnr/*_tr_content.html | tr -s ' \n' ' ' | grep -oE 'Numbers of (Setup|Hold) Violated Endpoints:? *[0-9]+|[0-9]+ clk_[a-z]+ [0-9.]+[(]MHz[)] [0-9.]+[(]MHz[)] [0-9]+' | sort -u
