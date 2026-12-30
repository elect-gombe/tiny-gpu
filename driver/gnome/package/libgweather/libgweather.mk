LIBGWEATHER_VERSION = 4.6.0
LIBGWEATHER_SOURCE = libgweather-4.6.0.tar.xz
LIBGWEATHER_SITE = https://download.gnome.org/sources/libgweather/4.6
LIBGWEATHER_LICENSE = GPL-2.0+
LIBGWEATHER_INSTALL_STAGING = YES
LIBGWEATHER_DEPENDENCIES = host-pkgconf host-libglib2 gobject-introspection libglib2 geocode-glib gweather-locations json-glib libsoup3 libxml2
LIBGWEATHER_CONF_OPTS = -Denable_vala=false -Dgtk_doc=false -Dtests=false
# (pkg-config gives the PC's way to the file of places)
define LIBGWEATHER_PLACES
	$(SED) "s#'GWEATHER_LOCATIONS_DB', locations_bin#'GWEATHER_LOCATIONS_DB', '/usr/lib/gweather-locations/Locations.bin'#" $(@D)/libgweather/meson.build
endef
LIBGWEATHER_POST_PATCH_HOOKS += LIBGWEATHER_PLACES
$(eval $(meson-package))
