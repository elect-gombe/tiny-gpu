LIBGUSB_VERSION = 0.4.9
LIBGUSB_SOURCE = libgusb-$(LIBGUSB_VERSION).tar.xz
LIBGUSB_SITE = https://github.com/hughsie/libgusb/releases/download/$(LIBGUSB_VERSION)
LIBGUSB_LICENSE = LGPL-2.1+
LIBGUSB_LICENSE_FILES = COPYING
LIBGUSB_INSTALL_STAGING = YES
LIBGUSB_DEPENDENCIES = host-pkgconf libglib2 libusb json-glib hwdata
LIBGUSB_CONF_OPTS = -Dtests=false -Dvapi=false -Ddocs=false -Dintrospection=false -Dusb_ids=/usr/share/hwdata/usb.ids
$(eval $(meson-package))
