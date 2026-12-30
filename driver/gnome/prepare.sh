#!/bin/bash
# prepare.sh BUILDROOT GET: Buildroot 2026.11's Wayland and settings schemas are older than Mutter 51 wants: newer versions, with the hashes of the files in GET (checked there)
cd "$1" || exit; G=$2
up() { sed -i "$1" package/$2/$2.mk; f=$(basename "$G"/$3); grep -q "$f" package/$2/$2.hash || printf 'sha256  %s  %s\n' "$(sha256sum < "$G/$f" | cut -d' ' -f1)" "$f" >> package/$2/$2.hash; mkdir -p "${DL:-dl}/$2"; cp "$G/$f" "${DL:-dl}/$2/"; }
up 's/^WAYLAND_VERSION = .*/WAYLAND_VERSION = 1.26.0/' wayland 'wayland-1.26.0.tar.xz'
up 's/^GSETTINGS_DESKTOP_SCHEMAS_VERSION_MAJOR = .*/GSETTINGS_DESKTOP_SCHEMAS_VERSION_MAJOR = 51/' gsettings-desktop-schemas 'gsettings-desktop-schemas-51.0.tar.xz'
sed -i -e '/-Dgallium-vc4-neon=/s/^M/#M/' -e '/^MESA3D_CONF_OPTS += -Ddisplay-info=/s/^/#/' -e '/^	-Ddisplay-info=disabled \\$/d' package/mesa3d/mesa3d.mk	# (Mesa 26.3 does not know them)
# what JavaScript wants to know about the settings' names (GDesktopEnums)
grep -q 'GOBJECT_INTROSPECTION' package/gsettings-desktop-schemas/gsettings-desktop-schemas.mk || sed -i 's/^GSETTINGS_DESKTOP_SCHEMAS_CONF_OPTS = .*/ifeq ($(BR2_PACKAGE_GOBJECT_INTROSPECTION),y)\nGSETTINGS_DESKTOP_SCHEMAS_DEPENDENCIES += gobject-introspection\nGSETTINGS_DESKTOP_SCHEMAS_CONF_OPTS = -Dintrospection=true\nelse\nGSETTINGS_DESKTOP_SCHEMAS_CONF_OPTS = -Dintrospection=false\nendif/' package/gsettings-desktop-schemas/gsettings-desktop-schemas.mk
# QEMU looks for a file's existence (faccessat) on the PC and not in the target's folders: tell the compiler of the descriptions for JavaScript where they really are
grep -q 'share/gir-1.0' package/gobject-introspection/g-ir-compiler.in || sed -i 's#/g-ir-compiler.real "\$@"#/g-ir-compiler.real "$@" --includedir="$(dirname "$0")/../share/gir-1.0"#' package/gobject-introspection/g-ir-compiler.in
