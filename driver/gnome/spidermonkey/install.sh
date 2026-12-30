#!/bin/bash
# install.sh OBJ TREE HOST_DIR: puts what build.sh made (OBJ: its obj/) into TREE as /usr/..., for package/mozjs. HOST_DIR: Buildroot's host/
set -e; O=$1 D=$2/usr; [ ! -e "$2" ] || { echo "$2 is there already"; exit 1; }; mkdir -p "$D/lib/pkgconfig" "$D/include/mozjs-140"
cp -rL "$O"/dist/include/. "$D/include/mozjs-140/"; cp "$O/js/src/js-config.h" "$D/include/mozjs-140/"
"$3/bin/riscv32-linux-strip" -o "$D/lib/libmozjs-140.so" "$O/dist/bin/libmozjs-140.so"
sed 's#^\(prefix\|exec_prefix\)=.*#\1=/usr#; s#^libdir=.*#libdir=/usr/lib#; s#^includedir=.*#includedir=/usr/include#; s#^Cflags:#Cflags: -DXP_UNIX#' "$O/js/src/build/js.pc" > "$D/lib/pkgconfig/mozjs-140.pc"
