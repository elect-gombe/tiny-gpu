# gwcheck.sh DIR : Gowin's placement in DIR (WSL path): registers shut off, and slots kept
cd ~/place16t/work; P=$(cd "$(dirname "$(readlink -f "$0")")" && pwd); D=$1; rm -f $D/free
python3 ~/place16t/tiny-gpu/syn/x138/place/export.py $D/net.vg - $D/prj/impl/pnr/net.db $D/free; echo "exit $?"
python3 $P/slotcheck.py $D/net.vg $D/prj/impl/pnr/net.db $D/x.cst.slots
