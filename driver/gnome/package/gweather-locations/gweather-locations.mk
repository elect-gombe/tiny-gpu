GWEATHER_LOCATIONS_VERSION = 2026.2
GWEATHER_LOCATIONS_SOURCE = gweather-locations-$(GWEATHER_LOCATIONS_VERSION).tar.xz
GWEATHER_LOCATIONS_SITE = https://download.gnome.org/sources/gweather-locations/2026
GWEATHER_LOCATIONS_LICENSE = GPL-2.0+
GWEATHER_LOCATIONS_INSTALL_STAGING = YES
# (its own build asks for a Python with GObject: the PC's /usr/bin/python3 has it, Buildroot's has not. The file has the byte order of the PC, which is the target's too)
define GWEATHER_LOCATIONS_BUILD_CMDS
	env -i PATH=/usr/bin:/bin /usr/bin/python3 $(@D)/build-aux/gen_locations_variant.py $(@D)/data/Locations.xml $(@D)/Locations.bin
	printf 'prefix=/usr\ndatadir=$${prefix}/share\nlibdir=$${prefix}/lib\nlocations_dtd=$${datadir}/gweather-locations/locations.dtd\nlocations_xml=$${datadir}/gweather-locations/Locations.xml\nlocations_db=$${libdir}/gweather-locations/Locations.bin\n\nName: gweather-locations\nDescription: Locations database for libgweather\nVersion: $(GWEATHER_LOCATIONS_VERSION)\n' > $(@D)/gweather-locations.pc
endef
define GWEATHER_LOCATIONS_INSTALL
	$(INSTALL) -D -m 644 $(@D)/Locations.bin $(1)/usr/lib/gweather-locations/Locations.bin
	$(INSTALL) -D -m 644 $(@D)/data/Locations.xml $(1)/usr/share/gweather-locations/Locations.xml
	$(INSTALL) -D -m 644 $(@D)/data/locations.dtd $(1)/usr/share/gweather-locations/locations.dtd
	$(INSTALL) -D -m 644 $(@D)/gweather-locations.pc $(1)/usr/share/pkgconfig/gweather-locations.pc
endef
define GWEATHER_LOCATIONS_INSTALL_STAGING_CMDS
	$(call GWEATHER_LOCATIONS_INSTALL,$(STAGING_DIR))
endef
define GWEATHER_LOCATIONS_INSTALL_TARGET_CMDS
	$(call GWEATHER_LOCATIONS_INSTALL,$(TARGET_DIR))
endef
$(eval $(generic-package))
