#!/bin/bash
# disk.sh ROOTFS.tar TINYGPU.ko OUT.ext4 [LIBGALLIUM.so]: the guest's disk (no root rights needed: the files are root's inside a user namespace of its own)
H=$(cd "$(dirname "$0")" && pwd); export H T=$(mktemp -d) TAR=$(realpath "$1") KO=$(realpath "$2") OUT=$(realpath -m "$3") LIB=${4:+$(realpath "$4")}
unshare -r bash -ec 'tar xf "$TAR" --no-same-owner -C "$T" --exclude="./dev/*"; install -m 644 "$KO" "$T/root/tinygpu.ko"; install -m 644 "$H/weston.ini" "$T/etc/weston.ini"; install -m 755 "$H/S90desktop" "$T/etc/init.d/S90desktop"
[ -z "$LIB" ] || install -m 755 "$LIB" "$T/usr/lib/"
rm -f "$OUT"; truncate -s 700M "$OUT"; mke2fs -q -t ext4 -d "$T" "$OUT"'; r=$?; chmod -R u+w "$T"; rm -rf "$T"; [ $r = 0 ] && ls -l "$OUT"; exit $r
