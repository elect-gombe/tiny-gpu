#!/bin/sh
# unbind.sh N [RECTS]: on the board or in QEMU, as root: the GPU's driver taken off its device and put on again N times while programs draw; each time the drawing is checked afterwards. Nobody else may hold the screen
D=/sys/bus/platform/drivers/tinygpu; d=$(ls $D | grep -m1 gpu@); [ -n "$d" ] || d=$(ls -l $D | sed -n 's/.* \([^ ]*\) -> .*devices.*/\1/p' | head -1); R=${2:-rects}; echo "device $d"; i=0; bad=0; dmesg > /tmp/rm0
while [ $i -lt $1 ]; do i=$((i+1)); (while [ ! -e /tmp/rmstop ]; do $R $i 16 > /dev/null 2>&1 || sleep .05; done) & w=$!
	sleep 1; [ $((i % 2)) = 0 ] && sleep .3; echo $d > $D/unbind; u=$?; sleep .5; touch /tmp/rmstop; wait $w; rm /tmp/rmstop; [ -e /dev/dri/card0 ] && g=there || g=gone
	echo $d > $D/bind; b=$?; k=0; while [ ! -e /dev/dri/card0 ] && [ $k -lt 30 ]; do sleep .1; k=$((k+1)); done; r=$($R $i 16 2>&1 | tail -1); echo "$r" | grep -q " 0 wrong" || bad=$((bad+1)); echo "round $i: off $u, card $g, on $b; $r"; done
dmesg | tail -n +$(($(wc -l < /tmp/rm0)+1)) | grep -iE "warn|oops|bug|unable|hang|reset|error|call trace|refcount" | head; echo "UNBIND END, wrong $bad"
