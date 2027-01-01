#!/bin/sh
# the light desktop without systemd: the GPU's driver (if it is not in the kernel), then labwc with a terminal. desk.sh [PROGRAM ..]
export XDG_RUNTIME_DIR=/run/user/0 HOME=/root LANG=C.UTF-8 XCURSOR_THEME=Adwaita TINYGPU=drm LIBSEAT_BACKEND=builtin WLR_DRM_DEVICES=/dev/dri/card0 WLR_LIBINPUT_NO_DEVICES=1 WLR_RENDERER_ALLOW_SOFTWARE=1 XDG_SEAT=seat0 XDG_VTNR=1 XKB_DEFAULT_LAYOUT=${XKB_DEFAULT_LAYOUT:-jp}
mkdir -p $XDG_RUNTIME_DIR; chmod 700 $XDG_RUNTIME_DIR
opt() { sed -n "s/.*\b$1=\([^ ]*\).*/\1/p" /proc/cmdline; }
export TINYGPU_DEBUG=${TINYGPU_DEBUG:-$(opt tg.debug)}
[ -d /sys/module/tinygpu ] || insmod /root/tinygpu.ko share=1 fixed_size=${FIXED:-0} no_irq=${NOIRQ:-1} || exit 1
k=0; while [ ! -e /dev/dri/card0 ] && [ $k -lt 50 ]; do sleep .1; k=$((k + 1)); done
exec labwc -s "${*:-foot}" > /tmp/labwc.log 2>&1
