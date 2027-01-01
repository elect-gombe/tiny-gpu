#!/bin/bash
# driver/wlroots/install.sh WLROOTS: puts the renderer into the source of wlroots 0.20 (it is linked to this folder: change it here, build there)
set -e; W=$(realpath "$1"); H=$(cd "$(dirname "$0")/.." && pwd); mkdir -p "$W/render/tinygpu"
ln -sfn "$H/user" "$W/render/tinygpu/user"; ln -sfn "$H/uapi" "$W/render/tinygpu/uapi"; ln -sf "$H/wlroots/renderer.c" "$W/render/tinygpu/renderer.c"
grep -q tinygpu "$W/render/meson.build" || patch -d "$W" -p1 < "$H/wlroots/tinygpu.patch"
