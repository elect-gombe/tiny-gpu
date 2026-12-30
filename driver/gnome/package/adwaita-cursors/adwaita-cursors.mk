# (Buildroot's adwaita-icon-theme wants GTK 3)
ADWAITA_CURSORS_VERSION = 51.0
ADWAITA_CURSORS_SOURCE = adwaita-icon-theme-$(ADWAITA_CURSORS_VERSION).tar.xz
ADWAITA_CURSORS_SITE = https://download.gnome.org/sources/adwaita-icon-theme/51
ADWAITA_CURSORS_LICENSE = LGPL-3.0+ or CC-BY-SA-3.0
ADWAITA_CURSORS_LICENSE_FILES = COPYING
define ADWAITA_CURSORS_INSTALL_TARGET_CMDS
	mkdir -p $(TARGET_DIR)/usr/share/icons/Adwaita $(TARGET_DIR)/usr/share/icons/default
	cp -a $(@D)/Adwaita/. $(TARGET_DIR)/usr/share/icons/Adwaita/
	$(INSTALL) -D -m 644 $(@D)/index.theme $(TARGET_DIR)/usr/share/icons/Adwaita/index.theme
	$(INSTALL) -D -m 644 $(ADWAITA_CURSORS_PKGDIR)/hicolor.theme $(TARGET_DIR)/usr/share/icons/hicolor/index.theme
	printf '[Icon Theme]\nInherits=Adwaita\n' > $(TARGET_DIR)/usr/share/icons/default/index.theme
endef
$(eval $(generic-package))
