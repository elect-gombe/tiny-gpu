GEOCLUE_VERSION = 2.8.0
GEOCLUE_SOURCE = geoclue-2.8.0.tar.bz2
GEOCLUE_SITE = https://gitlab.freedesktop.org/geoclue/geoclue/-/archive/2.8.0
GEOCLUE_LICENSE = GPL-2.0+, LGPL-2.1+
GEOCLUE_INSTALL_STAGING = YES
GEOCLUE_DEPENDENCIES = host-pkgconf host-libglib2 gobject-introspection libglib2 
GEOCLUE_CONF_OPTS = -Dvapi=false -Dgtk-doc=false -Denable-backend=false -Ddemo-agent=false
$(eval $(meson-package))
