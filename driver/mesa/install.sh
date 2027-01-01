#!/bin/bash
# driver/mesa/install.sh MESA: puts the driver into the source of Mesa 26.3 (it is linked to this folder: change it here, build there)
set -e; M=$(realpath "$1"); H=$(cd "$(dirname "$0")/.." && pwd); D=$M/src/gallium/drivers/softpipe; ln -sfn "$H" "$D/tinygpu"
grep -q tinygpu "$D/meson.build" || patch -d "$M" -p1 < "$H/mesa/softpipe.patch"
grep -q tinygpu "$M/src/egl/drivers/dri2/platform_wayland.c" || patch -d "$M" -p1 < "$H/mesa/wayland.patch"
