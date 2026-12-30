GEOCODE_GLIB_VERSION = 3.26.4
GEOCODE_GLIB_SOURCE = geocode-glib-3.26.4.tar.xz
GEOCODE_GLIB_SITE = https://download.gnome.org/sources/geocode-glib/3.26
GEOCODE_GLIB_LICENSE = LGPL-2.0+
GEOCODE_GLIB_INSTALL_STAGING = YES
GEOCODE_GLIB_DEPENDENCIES = host-pkgconf host-libglib2 gobject-introspection libglib2 json-glib libsoup3
GEOCODE_GLIB_CONF_OPTS = -Dsoup2=false -Denable-gtk-doc=false -Denable-installed-tests=false -Denable-introspection=true
$(eval $(meson-package))
