LIBGDM_VERSION = 51.2
LIBGDM_SOURCE = gdm-$(LIBGDM_VERSION).tar.xz
LIBGDM_SITE = https://download.gnome.org/sources/gdm/51
LIBGDM_LICENSE = GPL-2.0+
LIBGDM_INSTALL_STAGING = YES
LIBGDM_DEPENDENCIES = host-pkgconf host-libglib2 accountsservice gobject-introspection json-glib libglib2 libgudev linux-pam polkit systemd
LIBGDM_CONF_OPTS = -Dgdm-xsession=false -Dplymouth=disabled -Dselinux=disabled -Dlibaudit=disabled -Dx11-support=false
# (the library alone)
define LIBGDM_ONLY
	$(SED) "/^subdir('/{/subdir('\(common\|libgdm\)')/!d}" $(@D)/meson.build
endef
LIBGDM_POST_PATCH_HOOKS += LIBGDM_ONLY
# (gnome-shell reads the login screen's settings even without one)
define LIBGDM_SETTINGS
	$(INSTALL) -D -m 644 $(@D)/data/org.gnome.login-screen.gschema.xml $(STAGING_DIR)/usr/share/glib-2.0/schemas/org.gnome.login-screen.gschema.xml
endef
LIBGDM_POST_INSTALL_STAGING_HOOKS += LIBGDM_SETTINGS
$(eval $(meson-package))
