COLORD_VERSION = 1.4.8
COLORD_SOURCE = colord-$(COLORD_VERSION).tar.xz
COLORD_SITE = https://www.freedesktop.org/software/colord/releases
COLORD_LICENSE = GPL-2.0+, LGPL-2.1+
COLORD_LICENSE_FILES = COPYING
COLORD_INSTALL_STAGING = YES
COLORD_DEPENDENCIES = host-pkgconf host-libglib2 libglib2 lcms2 libgudev libgusb sqlite
COLORD_CONF_OPTS = -Ddaemon=false -Dbash_completion=false -Dudev_rules=false -Dsystemd=false -Dargyllcms_sensor=false \
	-Dintrospection=false -Dtests=false -Dman=false -Ddocs=false -Dpnp_ids=/usr/share/hwdata/pnp.ids
# the colour profiles are made by programs that were just built for the target: left out
define COLORD_NO_PROFILES
	$(SED) "/subdir('\(profiles\|cmf\|illuminant\|ref\|ti1\|ti3\|figures\|wallpaper\|tests\)')/d" $(@D)/data/meson.build
endef
COLORD_POST_PATCH_HOOKS += COLORD_NO_PROFILES
$(eval $(meson-package))
