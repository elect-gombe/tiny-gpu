#!/bin/sh
# seed.sh IN.dtb OUT.dtb: fresh random bytes for the kernel in place of the 32 bytes a5 (board.dts)
at=$(LC_ALL=C grep -abo "$(printf "\245\245\245\245\245\245\245\245")" "$1" | head -1 | cut -d: -f1)
cp "$1" "$2"; [ -n "$at" ] && dd if=/dev/urandom of="$2" bs=1 seek=$at count=32 conv=notrunc 2> /dev/null
