#!/bin/bash
# layer.sh DIR OUT: dev-new.sq for the board's own gcc, made with the tool chain in DIR (setup.sh): the assembler filter, tg-gcc, tg-g++, tg-finish and the C library for --lrsc
set -e; here=$(cd "$(dirname "$0")"; pwd); D=$(cd "$1"; pwd); O=$(realpath "$2"); w=$(mktemp -d); trap 'rm -rf "$w"' EXIT; B=$w/r/usr/bin; L=$w/r/usr/lib/lrsc; mkdir -p "$B" "$L"
"$D/bin/tg-gcc" -Os -w -DAS_REAL='"/usr/libexec/as.real"' -o "$B/as" "$here/../as.c"; "$D/bin/tg-finish" "$B/as"
for f in "$D"/lrsc/lib/lib{c,m,pthread,dl,rt,util,crypt,resolv,xnet}.a; do cp "$f" "$L/"; done; "$D/tc/bin/riscv32-linux-strip" -g "$L"/*.a; cp "$here/../norw.py" "$B/norw.py"
for c in gcc g++; do cat > "$B/tg-$c" <<E
#!/bin/sh
# $c for this CPU. --andes: with Andes' own instructions; --lrsc: atomic operations by lr/sc, static (for a kernel without CONFIG_RISCV_NOA)
m=rv32imafdc_zicsr_zifencei; n=\$#; while [ \$n -gt 0 ]; do x=\$1; shift; n=\$((n - 1)); case \$x in --andes) m=\${m}_xandesperf5p0;; --lrsc) set -- "\$@" -Wa,--noa=lrsc -static -L/usr/lib/lrsc;; *) set -- "\$@" "\$x";; esac; done
exec $c -ffixed-t6 -mtune=andes-a25 -march=\$m "\$@"
E
done
cat > "$B/tg-finish" <<'E'
#!/bin/sh
# tg-finish FILE ..: strip, take out the atomic instructions of ready-made libraries, count what is left. Not after --lrsc
strip --strip-unneeded "$@" && python3 -I /usr/bin/norw.py "$@" | tail -n 1; r=0
for f; do n=$(objdump -d "$f" | grep -cE '	(amo[a-z]+\.w|lr\.w|sc\.w)'); [ "$n" = 0 ] || { echo "$f: $n atomic instructions left"; r=1; }; done; exit $r
E
chmod 755 "$B"/*; rm -f "$O"; mksquashfs "$w/r" "$O" -noappend -all-root -all-time 0 -comp xz -quiet > /dev/null; ls -l "$O"
