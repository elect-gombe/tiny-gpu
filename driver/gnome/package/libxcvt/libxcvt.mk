# only for the PC: mutter makes its list of screen modes with "cvt"
LIBXCVT_VERSION = 0.1.3
LIBXCVT_SOURCE = libxcvt-$(LIBXCVT_VERSION).tar.xz
LIBXCVT_SITE = https://xorg.freedesktop.org/archive/individual/lib
LIBXCVT_LICENSE = MIT
LIBXCVT_LICENSE_FILES = COPYING
$(eval $(host-meson-package))
