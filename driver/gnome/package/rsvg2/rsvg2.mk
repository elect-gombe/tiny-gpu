# what every package with cargo needs: no network, our Rust, Buildroot's linker and pkg-config
TINYGPU_CARGO_TARGET = riscv32gc-unknown-linux-gnu
TINYGPU_CARGO = env PATH=$(call qstrip,$(BR2_TINYGPU_RUST))/bin:$(BR_PATH) CARGO_HOME=$(@D)/cargo-home CARGO_NET_OFFLINE=true PKG_CONFIG=$(PKG_CONFIG_HOST_BINARY) PKG_CONFIG_ALLOW_CROSS=1 \
	CARGO_TARGET_RISCV32GC_UNKNOWN_LINUX_GNU_LINKER=$(TARGET_CC) CC_riscv32gc_unknown_linux_gnu=$(TARGET_CC) AR_riscv32gc_unknown_linux_gnu=$(TARGET_AR) CARGO_PROFILE_RELEASE_LTO=false
define TINYGPU_CARGO_HOME
	mkdir -p $(@D)/cargo-home
	printf '[source.crates-io]\nreplace-with = "here"\n[source.here]\ndirectory = "%s"\n' $(BR2_TINYGPU_CRATES) > $(@D)/cargo-home/config.toml
endef

RSVG2_VERSION = 2.63.5
RSVG2_SOURCE = librsvg-$(RSVG2_VERSION).tar.xz
RSVG2_SITE = https://download.gnome.org/sources/librsvg/2.63
RSVG2_LICENSE = LGPL-2.1+
RSVG2_INSTALL_STAGING = YES
RSVG2_DEPENDENCIES = host-pkgconf cairo gdk-pixbuf gobject-introspection harfbuzz libglib2 libxml2 pango
RSVG2_PRE_BUILD_HOOKS += TINYGPU_CARGO_HOME
define RSVG2_BUILD_CMDS
	cd $(@D) && $(TINYGPU_CARGO) cargo rustc --release --offline --locked --target $(TINYGPU_CARGO_TARGET) -p librsvg-c --features capi,pixbuf --lib --crate-type cdylib -- -C link-arg=-Wl,-soname,librsvg-2.so.2
	BR="$(@D)" STAGING="$(STAGING_DIR)" HOST="$(HOST_DIR)" CC="$(TARGET_CC)" CFLAGS="$(TARGET_CFLAGS)" VERSION=$(RSVG2_VERSION) LIB=$(@D)/target/$(TINYGPU_CARGO_TARGET)/release/liblibrsvg_c.so bash $(BR2_EXTERNAL_TINYGPU_PATH)/package/rsvg2/finish.sh
	cd $(@D) && $(TINYGPU_CARGO) SYSTEM_DEPS_LIBRSVG_NO_PKG_CONFIG=1 SYSTEM_DEPS_LIBRSVG_LIB=rsvg-2 SYSTEM_DEPS_LIBRSVG_SEARCH_NATIVE=$(@D)/tg/usr/lib cargo build --release --offline --locked --target $(TINYGPU_CARGO_TARGET) -p pixbufloader-svg
endef
define RSVG2_INSTALL_STAGING_CMDS
	cp -a $(@D)/tg/usr/. $(STAGING_DIR)/usr/
endef
define RSVG2_INSTALL_TARGET_CMDS
	mkdir -p $(TARGET_DIR)/usr/lib/girepository-1.0
	cp -a $(@D)/tg/usr/lib/*.so* $(TARGET_DIR)/usr/lib/
	cp -a $(@D)/tg/usr/lib/girepository-1.0/. $(TARGET_DIR)/usr/lib/girepository-1.0/
	$(INSTALL) -D -m 755 $(@D)/target/$(TINYGPU_CARGO_TARGET)/release/libpixbufloader_svg.so $(TARGET_DIR)/usr/lib/gdk-pixbuf-2.0/2.10.0/loaders/libpixbufloader_svg.so
endef
# (gdk-pixbuf writes its list of formats itself: ours comes to it at the very end. GNOME Shell reads its one-colour icons this way)
define RSVG2_TELL_GDK_PIXBUF
	grep -q pixbufloader_svg $(TARGET_DIR)/usr/lib/gdk-pixbuf-2.0/2.10.0/loaders.cache || cat $(RSVG2_PKGDIR)/loaders.cache >> $(TARGET_DIR)/usr/lib/gdk-pixbuf-2.0/2.10.0/loaders.cache
endef
RSVG2_TARGET_FINALIZE_HOOKS += RSVG2_TELL_GDK_PIXBUF
$(eval $(generic-package))
