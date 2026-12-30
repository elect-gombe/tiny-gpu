GJS_VERSION = 1.90.2
GJS_SOURCE = gjs-$(GJS_VERSION).tar.xz
GJS_SITE = https://download.gnome.org/sources/gjs/1.90
GJS_LICENSE = MIT, LGPL-2.0+
GJS_LICENSE_FILES = COPYING
GJS_INSTALL_STAGING = YES
GJS_DEPENDENCIES = host-pkgconf host-libglib2 cairo gobject-introspection libffi libglib2 mozjs
GJS_CONF_OPTS = -Dreadline=disabled -Dprofiler=disabled -Dinstalled_tests=false -Dskip_dbus_tests=true -Dskip_gtk_tests=true
# (small programs of its configuration are run: by QEMU)
GJS_MESON_EXTRA_BINARIES = exe_wrapper='$(STAGING_DIR)/usr/bin/g-ir-scanner-qemuwrapper'
$(eval $(meson-package))
