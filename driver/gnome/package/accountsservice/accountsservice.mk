ACCOUNTSSERVICE_VERSION = 23.13.9
ACCOUNTSSERVICE_SOURCE = accountsservice-23.13.9.tar.xz
ACCOUNTSSERVICE_SITE = https://www.freedesktop.org/software/accountsservice
ACCOUNTSSERVICE_LICENSE = GPL-3.0+
ACCOUNTSSERVICE_INSTALL_STAGING = YES
ACCOUNTSSERVICE_DEPENDENCIES = host-pkgconf host-libglib2 gobject-introspection libglib2 dbus polkit systemd
ACCOUNTSSERVICE_CONF_OPTS = -Dvapi=false -Dadmin_group=wheel -Dintrospection=true
ACCOUNTSSERVICE_MESON_EXTRA_BINARIES = exe_wrapper='$(STAGING_DIR)/usr/bin/g-ir-scanner-qemuwrapper'
# (its tests want a small C library of their own that no longer compiles)
define ACCOUNTSSERVICE_NO_TESTS
	$(SED) "/^subdir('tests')/d" $(@D)/meson.build
endef
ACCOUNTSSERVICE_POST_PATCH_HOOKS += ACCOUNTSSERVICE_NO_TESTS
$(eval $(meson-package))
