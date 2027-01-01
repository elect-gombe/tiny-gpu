# SPDX-License-Identifier: MIT
# labwc: the light desktop of the Raspberry Pi, on wlroots. Without X11, SVG buttons and icons of windows
LABWC_VERSION = 0.20.4
LABWC_SITE = $(call github,labwc,labwc,$(LABWC_VERSION))
LABWC_LICENSE = GPL-2.0-only
LABWC_LICENSE_FILES = LICENSE
LABWC_DEPENDENCIES = host-pkgconf wlroots wayland wayland-protocols libxkbcommon libdrm libxml2 libglib2 cairo pango libinput pixman libpng
LABWC_CONF_OPTS = -Dman-pages=disabled -Dxwayland=disabled -Dsvg=disabled -Dicon=disabled -Dnls=disabled -Dsystemd-session=disabled
$(eval $(meson-package))
