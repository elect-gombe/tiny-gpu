# gwcheck.sh DIR (Ubuntu): Gowin's placement in DIR (WSL path): registers shut off, and slots kept
. "$(dirname "$(readlink -f "$0")")/../lib/env.sh"
D=$1
cd ~/place16t/work || exit 1
rm -f $D/free
python3 ~/place16t/tiny-gpu/syn/x138/place/export.py $D/net.vg - $D/prj/impl/pnr/net.db $D/free
echo "exit $?"
python3 "$S/slots/slotcheck.py" $D/net.vg $D/prj/impl/pnr/net.db $D/x.cst.slots
