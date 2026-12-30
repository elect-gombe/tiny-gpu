MUTTER_VERSION = 51.2
MUTTER_SOURCE = mutter-$(MUTTER_VERSION).tar.xz
MUTTER_SITE = https://download.gnome.org/sources/mutter/51
MUTTER_LICENSE = GPL-2.0+
MUTTER_LICENSE_FILES = COPYING
MUTTER_INSTALL_STAGING = YES
MUTTER_DEPENDENCIES = host-pkgconf host-libglib2 host-libxcvt host-wayland host-python-docutils at-spi2-core colord graphene \
	gsettings-desktop-schemas harfbuzz lcms2 libdisplay-info libdrm libegl libei libfribidi libgbm libgles libgudev libinput libxkbcommon pango pixman \
	systemd wayland wayland-protocols xkeyboard-config
MUTTER_CONF_OPTS = -Dopengl=false -Dgles2=true -Degl=true -Dxwayland=false -Dremote_desktop=false -Dlibgnome_desktop=false -Dlibwacom=false \
	-Dsound_player=false -Dstartup_notification=false -Dintrospection=false -Dcogl_tests=false -Dclutter_tests=false -Dmutter_tests=false \
	-Dtests=disabled -Dprofiler=false -Dinstalled_tests=false -Dbash_completion=false -Ddevkit=disabled -Dudev_dir=/usr/lib/udev
$(eval $(meson-package))
