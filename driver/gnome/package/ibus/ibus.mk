IBUS_VERSION = 1.5.33
IBUS_SOURCE = ibus-1.5.33.tar.gz
IBUS_SITE = https://github.com/ibus/ibus/releases/download/1.5.33
IBUS_LICENSE = LGPL-2.1+
IBUS_INSTALL_STAGING = YES
IBUS_DEPENDENCIES = host-pkgconf host-libglib2 gobject-introspection libglib2 dbus json-glib iso-codes wayland wayland-protocols libxkbcommon
IBUS_CONF_OPTS = --disable-appindicator --disable-gtk2 --disable-gtk3 --disable-gtk4 --disable-xim --disable-setup --disable-ui --disable-libnotify --disable-dconf --disable-emoji-dict --disable-unicode-dict --disable-python2 --disable-tests --enable-introspection=yes --enable-vala=no --disable-systemd-services
$(eval $(autotools-package))
