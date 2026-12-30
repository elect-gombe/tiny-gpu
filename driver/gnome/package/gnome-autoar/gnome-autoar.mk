GNOME_AUTOAR_VERSION = 0.5.2
GNOME_AUTOAR_SOURCE = gnome-autoar-0.5.2.tar.xz
GNOME_AUTOAR_SITE = https://download.gnome.org/sources/gnome-autoar/0.5
GNOME_AUTOAR_LICENSE = LGPL-2.1+
GNOME_AUTOAR_INSTALL_STAGING = YES
GNOME_AUTOAR_DEPENDENCIES = host-pkgconf host-libglib2 gobject-introspection libglib2 libarchive
GNOME_AUTOAR_CONF_OPTS = -Dintrospection=enabled
$(eval $(meson-package))
