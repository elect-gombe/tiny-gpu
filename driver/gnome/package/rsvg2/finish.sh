#!/bin/bash
# what librsvg's own build does after cargo: headers, the .pc file, the description for JavaScript. (from rsvg2.mk)
set -e; D=$BR/tg/usr; I=$D/include/librsvg-2.0/librsvg; rm -rf "$BR/tg"; mkdir -p "$I" "$D/lib/pkgconfig" "$D/lib/girepository-1.0" "$D/share/gir-1.0"; IFS=. read -r a b c <<< "$VERSION"
cp "$BR"/include/librsvg/*.h "$I/"; for f in "$BR"/include/librsvg/*.in; do sed "s/@LIBRSVG_MAJOR_VERSION@/$a/g; s/@LIBRSVG_MINOR_VERSION@/$b/g; s/@LIBRSVG_MICRO_VERSION@/$c/g; s/@PACKAGE_VERSION@/$VERSION/g; s/@VERSION@/$VERSION/g; s/@LIBRSVG_HAVE_PIXBUF@/1/g" "$f" > "$I/$(basename "$f" .in)"; done; ! grep -n '@[A-Z_]*@' "$I"/*.h
cp "$LIB" "$D/lib/librsvg-2.so.2"; ln -s librsvg-2.so.2 "$D/lib/librsvg-2.so"
printf 'prefix=/usr\nlibdir=${prefix}/lib\nincludedir=${prefix}/include\n\nName: librsvg\nDescription: library that renders svg files\nVersion: %s\nRequires: glib-2.0, gio-2.0, gdk-pixbuf-2.0, cairo\nLibs: -L${libdir} -lrsvg-2\nCflags: -I${includedir}/librsvg-2.0\n' "$VERSION" > "$D/lib/pkgconfig/librsvg-2.0.pc"
export PKG_CONFIG=$HOST/bin/pkg-config; G=$STAGING/usr/bin; [ -x "$G/g-ir-scanner" ] || G=$HOST/bin
# (rsvg.h first: the others use its types)
CC=$CC "$G/g-ir-scanner" --warn-all --namespace=Rsvg --nsversion=2.0 --identifier-prefix=Rsvg --symbol-prefix=rsvg --c-include=librsvg/rsvg.h --include=GLib-2.0 --include=GObject-2.0 --include=Gio-2.0 --include=cairo-1.0 --include=GdkPixbuf-2.0 --pkg-export=librsvg-2.0 \
	--pkg=glib-2.0 --pkg=gio-2.0 --pkg=gdk-pixbuf-2.0 --pkg=cairo -I"$D/include/librsvg-2.0" -L"$D/lib" --library=rsvg-2 --output "$D/share/gir-1.0/Rsvg-2.0.gir" "$I/rsvg.h" $(ls "$I"/*.h | grep -v "/rsvg.h") 2>&1 || { r=$?; [ -s "$D/share/gir-1.0/Rsvg-2.0.gir" ] || exit $r; }
"$G/g-ir-compiler" --includedir="$STAGING/usr/share/gir-1.0" "$D/share/gir-1.0/Rsvg-2.0.gir" -o "$D/lib/girepository-1.0/Rsvg-2.0.typelib"
