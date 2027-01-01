#!/bin/bash
# setup.sh DIR [FOLDER]: a cross tool chain for Linux programs of the 138K's CPU (AE350, Andes A25) in DIR. FOLDER holds the two archives below; without it they are downloaded.
# Afterwards DIR/bin has tg-gcc, tg-g++ and tg-finish (README.md), and musl without atomic instructions in the place of the tool chain's own.
set -e -o pipefail; [ $# -ge 1 ] || { sed -n 2,3p "$0"; exit 1; }
here=$(cd "$(dirname "$0")"; pwd); mkdir -p "$1"; D=$(cd "$1"; pwd); F=$2
B=riscv32-ilp32d--musl--bleeding-edge-2026.08-1.tar.xz; M=musl-1.2.6.tar.gz
if [ -z "$F" ]; then F=$D/dl; mkdir -p "$F"; [ -f "$F/$B" ] || curl -fL -o "$F/$B" https://toolchains.bootlin.com/downloads/releases/toolchains/riscv32-ilp32d/tarballs/$B; [ -f "$F/$M" ] || curl -fL -o "$F/$M" https://musl.libc.org/releases/$M; fi
(cd "$F"; sha256sum -c --quiet) <<E
3d060e9dc4b5f45650e1402e4f141a473d8e1a08c3bd72a2c0baafb3e6c2a39d  $B
d585fd3b613c66151fc3249e8ed44f77020cb5e6c1e635a616d3f9f82460512a  $M
E
[ -d "$D/tc/bin" ] || { rm -rf "$D/tc.t"; mkdir "$D/tc.t"; tar xf "$F/$B" -C "$D/tc.t" --strip-components=1; mv "$D/tc.t" "$D/tc"; (cd "$D/tc"; ./relocate-sdk.sh > /dev/null 2>&1); }
T=$D/tc/riscv32-buildroot-linux-musl; A=$T/bin/as; [ -f "$A.real" ] || cp "$A" "$A.real"
gcc -O2 -Wall -Wextra -Wno-unused-parameter -DAS_REAL="\"$A.real\"" -o "$A.new" "$here/as.c"; mv "$A.new" "$A"
mkdir -p "$D/bin"; cp "$here/norw.py" "$D/bin/"
for c in gcc g++; do cat > "$D/bin/tg-$c" <<E
#!/bin/bash
# $c for the board. --andes: with Andes' own instructions (only for this CPU, not for QEMU); --lrsc: atomic operations by lr/sc, static with a musl of that kind (for a kernel without CONFIG_RISCV_NOA)
a=(-march=rv32imafdc_zicsr_zifencei); for x; do case \$x in --andes) a[0]+=_xandesperf5p0;; --lrsc) a+=(-Wa,--noa=lrsc -static "-L$D/lrsc/lib");; *) a+=("\$x");; esac; done
exec "$D/tc/bin/riscv32-linux-$c" -ffixed-t6 -mtune=andes-a25 "\${a[@]}"
E
done
cat > "$D/bin/tg-finish" <<E
#!/bin/bash
# tg-finish FILE ..: the last step for programs and libraries: strip, take out the atomic instructions that came from ready-made libraries (libstdc++, libgcc), and count what is left. Not after --lrsc
"$D/tc/bin/riscv32-linux-strip" --strip-unneeded "\$@" && python3 -I "$D/bin/norw.py" "\$@" | tail -1; r=0
for f; do n=\$("$T/bin/objdump" -d "\$f" | grep -cE '	(amo[a-z]+\.w|lr\.w|sc\.w)'); [ "\$n" = 0 ] || { echo "\$f: \$n atomic instructions left"; r=1; }; done; exit \$r
E
chmod 755 "$D"/bin/tg-*
if ! [ -f "$D/musl.ok" ]; then
	rm -rf "$D/musl"; mkdir "$D/musl"; tar xf "$F/$M" -C "$D/musl" --strip-components=1; cd "$D/musl"; for p in "$here"/musl/*.patch; do [ -f "$p" ] && patch -p1 -s < "$p"; done
	{ ./configure --target=riscv32-linux --prefix=/usr --syslibdir=/lib --disable-gcc-wrapper CC="$D/bin/tg-gcc" CFLAGS=-O2 CROSS_COMPILE="$D/tc/bin/riscv32-linux-"; make -j"$(nproc)"; } > "$D/musl.log" 2>&1 || { tail "$D/musl.log"; exit 1; }
	S=$T/sysroot; cp lib/libc.so "$S/lib/libc.so"; for f in lib/*.a lib/*.o; do d=$(find "$S" -name "${f##*/}" -type f | head -1); [ -z "$d" ] || cp "$f" "$d"; done; touch "$D/musl.ok"
fi
if ! [ -f "$D/lrsc.ok" ]; then	# the C library for --lrsc
	rm -rf "$D/lrsc"; mkdir "$D/lrsc"; cd "$D/lrsc"
	{ ../musl/configure --target=riscv32-linux --prefix=/usr --disable-shared --disable-gcc-wrapper CC="$D/bin/tg-gcc" CFLAGS="-O2 -Wa,--noa=lrsc" CROSS_COMPILE="$D/tc/bin/riscv32-linux-"; make -j"$(nproc)"; } > "$D/lrsc.log" 2>&1 || { tail "$D/lrsc.log"; exit 1; }
	touch "$D/lrsc.ok"
fi
echo "ready: $D/bin/tg-gcc ($("$D/bin/tg-gcc" -dumpversion))"
