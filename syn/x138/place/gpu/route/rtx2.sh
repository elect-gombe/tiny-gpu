# rtx2.sh NAME.. (Ubuntu-24.04): timing and moving data for the router; names with o8/e8/t8 are the
# 8-thread design
. "$(dirname "$(readlink -f "$0")")/../lib/env.sh"
for n in "$@"; do
  g=gsta16
  v=gw/f4/net.vg
  case $n in o8* | e8* | t8*)
    g=gsta8
    v=gw/e8/net.vg
    ;;
  esac
  python3 route/rtx.py $g $H/$n.pickle $v rt/$n.net rt/$n.tim 2>&1 |
    tail -${LINES_:-2} | cut -c1-700 &
done
wait
