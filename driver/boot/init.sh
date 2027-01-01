#!/bin/sh
# the first program: from the small files alone a shell; with /root.sq (the desktop's files, squashfs) that one becomes the root, changes stay in memory. rd.do=a+b;c on the command line: run first (+: space)
export PATH=/bin:/sbin:/usr/bin:/usr/sbin HOME=/root TERM=vt100 PS1='board# '
mount -t proc p /proc; mount -t sysfs s /sys; mount -t devtmpfs d /dev 2>/dev/null
if [ -f /root.sq ]; then
	mkdir -p /r /w; mount -t tmpfs w /w; mkdir -p /w/lo /w/up /w/wk; mv /root.sq /w/; mount -t squashfs -o loop,ro /w/root.sq /w/lo && mount -t overlay -o lowerdir=/w/lo,upperdir=/w/up,workdir=/w/wk o /r && { [ -d /mod ] && cp /mod/* /r/root/; [ -d /add ] && cp -a /add/. /r/; cp /init /r/init2; for m in dev proc sys; do mount --move /$m /r/$m; done; exec switch_root /r /init2; }
fi
mkdir -p /dev/pts /dev/shm /run/user/0; mount -t devpts d /dev/pts; mount -t tmpfs t /tmp; mount -t tmpfs t /run 2>/dev/null; mount -t debugfs d /sys/kernel/debug 2>/dev/null; hostname tang
echo; echo "Linux $(uname -r) on $(uname -m): $(cut -d' ' -f1 /proc/uptime) s after its start"; grep -E "MemTotal|MemAvailable" /proc/meminfo
# a card that sdboot has prepared: new random numbers for the next start, and /root stays on it
c=/dev/mmcblk0; if [ -b $c ] && [ -x /usr/bin/sdboot ] && sdboot $c seed; then [ -b ${c}p2 ] && mount -o noatime ${c}p2 /root && echo "/root is on the SD card: $(df -h /root | awk 'END { print $4 " free of " $2 }')"; fi
for x in $(cat /proc/cmdline); do case $x in rd.do=*) sh -c "$(echo "${x#rd.do=}" | tr '+' ' ')";; esac; done
c=/dev/$(sed 's/.*console=\([a-zA-Z0-9]*\).*/\1/' /proc/cmdline); [ -c "$c" ] || c=/dev/console
while :; do if [ -x /usr/bin/tginput ] && [ -c /dev/uinput ]; then setsid tginput $c sh < $c > $c 2>&1; else setsid sh -c "exec sh < $c > $c 2>&1"; fi; sleep 1; done
