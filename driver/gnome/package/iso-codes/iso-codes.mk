ISO_CODES_VERSION = 4.18.0
ISO_CODES_SOURCE = iso-codes_4.18.0.orig.tar.xz
ISO_CODES_SITE = https://deb.debian.org/debian/pool/main/i/iso-codes
ISO_CODES_LICENSE = LGPL-2.1+
ISO_CODES_INSTALL_STAGING = YES
ISO_CODES_DEPENDENCIES = host-pkgconf host-libglib2 gobject-introspection libglib2 host-gettext
ISO_CODES_CONF_OPTS = 
$(eval $(autotools-package))
