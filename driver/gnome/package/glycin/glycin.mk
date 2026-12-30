GLYCIN_VERSION = 2.2.6
GLYCIN_SOURCE = glycin-$(GLYCIN_VERSION).tar.xz
GLYCIN_SITE = https://download.gnome.org/sources/glycin/2.2
GLYCIN_LICENSE = MPL-2.0 or LGPL-2.1+
GLYCIN_INSTALL_STAGING = YES
GLYCIN_DEPENDENCIES = host-pkgconf fontconfig gobject-introspection libglib2 rsvg2
# (JPEG, PNG and SVG; no HEIF, JPEG XL and raw pictures of cameras: each needs one more library)
# (libseccomp does not know this machine: package/rust-seccomp stands in for it)
define GLYCIN_NO_LIBSECCOMP
	$(SED) "/^dependency('libseccomp'/d" $(@D)/glycin-loaders/meson.build
	$(SED) "/^ *dependency($$/{N;N;N;/'libseccomp'/d}" $(@D)/libglycin/meson.build
endef
GLYCIN_POST_PATCH_HOOKS += GLYCIN_NO_LIBSECCOMP
GLYCIN_CONF_OPTS = -Dloaders=glycin-image-rs,glycin-svg -Dlibglycin-gtk4=false -Dglycin-thumbnailer=false -Dvapi=false -Dtests=false -Dintrospection=true -Dlto=false
GLYCIN_CONF_ENV = $(TINYGPU_CARGO)
# (Meson hands cargo the bare pkgconf: tell it where our parts are)
GLYCIN_NINJA_ENV = $(TINYGPU_CARGO) PKG_CONFIG_SYSROOT_DIR=$(STAGING_DIR) PKG_CONFIG_LIBDIR=$(STAGING_DIR)/usr/lib/pkgconfig:$(STAGING_DIR)/usr/share/pkgconfig
GLYCIN_MESON_EXTRA_BINARIES = rust=['$(call qstrip,$(BR2_TINYGPU_RUST))/bin/rustc','--target=$(TINYGPU_CARGO_TARGET)','-Clinker=$(TARGET_CC)']
GLYCIN_MESON_EXTRA_PROPERTIES = rust_target='$(TINYGPU_CARGO_TARGET)'
# (its build sets a cargo home of its own)
define GLYCIN_CARGO_HOME
	mkdir -p $(@D)/buildroot-build/cargo-home
	printf '[source.crates-io]\nreplace-with = "here"\n[source.here]\ndirectory = "%s"\n' $(BR2_TINYGPU_CRATES) > $(@D)/buildroot-build/cargo-home/config.toml
endef
GLYCIN_PRE_BUILD_HOOKS += GLYCIN_CARGO_HOME
$(eval $(meson-package))
