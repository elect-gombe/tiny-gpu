GNOME_SHELL_VERSION = 51.2
GNOME_SHELL_SOURCE = gnome-shell-$(GNOME_SHELL_VERSION).tar.xz
GNOME_SHELL_SITE = https://download.gnome.org/sources/gnome-shell/51
GNOME_SHELL_LICENSE = GPL-2.0+
# (Buildroot makes the list of settings out of what is in staging)
GNOME_SHELL_INSTALL_STAGING = YES
GNOME_SHELL_DEPENDENCIES = host-patchelf host-pkgconf host-libglib2 accountsservice at-spi2-core gcr geoclue gjs glycin gnome-autoar gnome-desktop gobject-introspection gsettings-desktop-schemas \
	ibus json-glib libadwaita libgdm libgtk4 libgweather libsoup3 libxml2 mutter pango polkit pulseaudio rsvg2 systemd upower
GNOME_SHELL_CONF_OPTS = -Dcamera_monitor=false -Dextensions_tool=false -Dgtk_doc=false -Dman=false -Dtests=false -Dnetworkmanager=false -Dportal_helper=false -Dsystemd=true
GNOME_SHELL_MESON_EXTRA_BINARIES = exe_wrapper='$(STAGING_DIR)/usr/bin/g-ir-scanner-qemuwrapper'
# (gjs is only named in a file for the target, never run here)
# (and pkg-config gives the PC's way to Mutter's folder)
define GNOME_SHELL_NAME_GJS
	$(SED) "s#^gjs = find_program('gjs')#gjs_path = '/usr/bin/gjs'#" $(@D)/meson.build
	$(SED) "s#gjs.full_path()#gjs_path#" $(@D)/js/dbusServices/meson.build
	$(SED) "/DMUTTER_TYPELIB_DIR/s#mutter_typelibdir#'/usr/lib/mutter-51'#" $(@D)/src/meson.build
endef
GNOME_SHELL_POST_PATCH_HOOKS += GNOME_SHELL_NAME_GJS
# (its own libraries and Mutter's are in folders of their own; the way to Mutter's is lost when Buildroot cleans the paths)
define GNOME_SHELL_WAY_TO_MUTTER
	$(HOST_DIR)/bin/patchelf --set-rpath /usr/lib/gnome-shell:/usr/lib/mutter-51 $(TARGET_DIR)/usr/bin/gnome-shell
	for f in $(TARGET_DIR)/usr/lib/gnome-shell/*.so; do $(HOST_DIR)/bin/patchelf --set-rpath /usr/lib/gnome-shell:/usr/lib/mutter-51 $$f || exit 1; done
endef
GNOME_SHELL_POST_INSTALL_TARGET_HOOKS += GNOME_SHELL_WAY_TO_MUTTER
define GNOME_SHELL_SETTINGS
	$(INSTALL) -D -m 644 $(GNOME_SHELL_PKGDIR)/org.gnome.settings-daemon.gschema.xml $(STAGING_DIR)/usr/share/glib-2.0/schemas/org.gnome.settings-daemon.gschema.xml
	printf "[org.gnome.shell]\nfavorite-apps=['org.tinygpu.Terminal.desktop','org.tinygpu.Triangle.desktop']\n" > $(STAGING_DIR)/usr/share/glib-2.0/schemas/20_tinygpu.gschema.override
endef
GNOME_SHELL_POST_INSTALL_STAGING_HOOKS += GNOME_SHELL_SETTINGS
$(eval $(meson-package))
