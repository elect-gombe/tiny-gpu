GNOME_DESKTOP_VERSION = 51.0
GNOME_DESKTOP_SOURCE = gnome-desktop-51.0.tar.xz
GNOME_DESKTOP_SITE = https://download.gnome.org/sources/gnome-desktop/51
GNOME_DESKTOP_LICENSE = GPL-2.0+, LGPL-2.0+
GNOME_DESKTOP_INSTALL_STAGING = YES
GNOME_DESKTOP_DEPENDENCIES = host-pkgconf host-libglib2 gobject-introspection libglib2 gdk-pixbuf fontconfig gsettings-desktop-schemas iso-codes libgtk4 systemd xkeyboard-config
GNOME_DESKTOP_CONF_OPTS = -Ddesktop_docs=false -Ddebug_tools=false -Dlegacy_library=false -Dqr=enabled
$(eval $(meson-package))
