LIBADWAITA_VERSION = 1.10.0
LIBADWAITA_SOURCE = libadwaita-1.10.0.tar.xz
LIBADWAITA_SITE = https://download.gnome.org/sources/libadwaita/1.10
LIBADWAITA_LICENSE = LGPL-2.1+
LIBADWAITA_INSTALL_STAGING = YES
LIBADWAITA_DEPENDENCIES = host-pkgconf host-libglib2 gobject-introspection libglib2 libgtk4 libfribidi
LIBADWAITA_CONF_OPTS = -Dintrospection=enabled -Dvapi=false -Dtests=false -Dexamples=false
$(eval $(meson-package))
