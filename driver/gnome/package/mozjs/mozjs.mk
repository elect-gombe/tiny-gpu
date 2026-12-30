MOZJS_VERSION = 140.17.0
MOZJS_SITE = $(or $(call qstrip,$(BR2_PACKAGE_MOZJS_TREE)),/nowhere)
MOZJS_SITE_METHOD = local
MOZJS_LICENSE = MPL-2.0
MOZJS_INSTALL_STAGING = YES
MOZJS_DEPENDENCIES = zlib
define MOZJS_INSTALL_STAGING_CMDS
	cp -a $(@D)/usr/. $(STAGING_DIR)/usr/
endef
define MOZJS_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 755 $(@D)/usr/lib/libmozjs-140.so $(TARGET_DIR)/usr/lib/libmozjs-140.so
endef
$(eval $(generic-package))
