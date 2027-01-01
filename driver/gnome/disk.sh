#!/bin/bash
# disk.sh ROOTFS.tar TINYGPU.ko OUT.ext4 [LIBGALLIUM.so]: the guest's disk (no root rights needed: every file is root's, the desktop's start gives the user their own folder)
H=$(cd "$(dirname "$0")" && pwd); export H T=$(mktemp -d) TAR=$(realpath "$1") KO=$(realpath "$2") OUT=$(realpath -m "$3") LIB=${4:+$(realpath "$4")}
unshare -r bash -ec 'tar xf "$TAR" --no-same-owner -C "$T" --exclude="./dev/*"; mkdir -p "$T/h"; cp -r --no-preserve=ownership "$H/root/." "$T/"; chmod 755 "$T"/usr/lib/tinygpu/*; install -m 644 "$KO" "$T/root/tinygpu.ko"
ln -sf ../desktop.service "$T/etc/systemd/system/multi-user.target.wants/desktop.service"; rm -f "$T/etc/systemd/system/multi-user.target.wants/seatd.service"
[ -d "$T/usr/lib/locale/C.utf8" ] || { mkdir -p "$T/usr/lib/locale"; cp -rL /usr/lib/locale/C.utf8 "$T/usr/lib/locale/"; }     # characters beyond ASCII in the terminal: the build has no localedef, that of the PC is the same
[ -f "$T/usr/share/mime/mime.cache" ] || { mkdir -p "$T/usr/share/mime/packages"; cp /usr/share/mime/packages/freedesktop.org.xml "$T/usr/share/mime/packages/"; update-mime-database "$T/usr/share/mime"; }     # without it a browser takes every local file for plain text (package shared-mime-info)
[ -z "$LIB" ] || install -m 755 "$LIB" "$T/usr/lib/"
rm -f "$OUT"; truncate -s ${SIZE:-1200M} "$OUT"; mke2fs -q -t ext4 -d "$T" "$OUT"'; r=$?; chmod -R u+w "$T"; rm -rf "$T"; [ $r = 0 ] && ls -l "$OUT"; exit $r
