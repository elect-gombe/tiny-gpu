# slot.sh : waits until fewer than two of our Gowin runs are going (a run counts from its folder's run.log until its net.fs)
cd "$(dirname "$0")"; for i in $(seq 1 1000); do k=0; for g in gw/*/; do case $g in gw/try_*) continue;; esac; [ -f $g/run.log ] && [ ! -f $g/prj/impl/pnr/net.fs ] && [ ! -f $g/prj/impl/pnr/net.tr.gz ] && k=$((k+1)); done; [ $k -lt 2 ] && exit 0; sleep 7; done; exit 1
