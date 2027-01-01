#!/bin/bash
# test.sh DIR [OUT]: the tool chain of setup.sh: every form of every atomic operation, threads, C++ with threads, and Andes' instructions against plain ones. Runs them with qemu-riscv32 (QEMU=..);
# the programs stay in OUT, for the board: there `for f in *.t; do ./$f; done`
set -e; here=$(cd "$(dirname "$0")"; pwd); D=$(cd "$1"; pwd); O=${2:-$(mktemp -d)}; mkdir -p "$O"; cd "$O"; G=$D/bin/tg-gcc; Q=${QEMU:-qemu-riscv32}; rm -f ./*.t
for o in -O0 -O2; do $G $o -w -static -o forms$o.t "$here/forms.c" & $G $o -w -static --lrsc -o forms$o-lrsc.t "$here/forms.c" & done
$G -O2 -w -static -DN=${N:-1000000} -o stress.t "$here/stress.c" & $G -O2 -w -static --lrsc -DN=${N:-1000000} -o stress-lrsc.t "$here/stress.c" &
"$D/bin/tg-g++" -O2 -static -o cpp.t "$here/cpp.cc" & "$D/bin/tg-g++" -O2 --andes -static -o cpp-andes.t "$here/cpp.cc" &
SEEDS=${SEEDS:-1 2 3 4}; for s in $SEEDS; do python3 "$here/gen.py" $s 250 > g$s.c; (o=-O2; case $((s % 4)) in 3) o=-Os;; 0) o=-O3;; esac; $G $o -w -fno-strict-aliasing -DV=0 -c -o g$s.0.o g$s.c; $G $o -w -fno-strict-aliasing --andes -DV=1 -c -o g$s.1.o g$s.c; $G -O2 -w -DMAIN -I"$here" -static -o nds$s.t g$s.c g$s.0.o g$s.1.o) & done
wait; "$D/bin/tg-finish" forms-O0.t forms-O2.t stress.t cpp.t cpp-andes.t nds?.t
OD=$D/tc/riscv32-buildroot-linux-musl/bin/objdump; for f in *-lrsc.t; do m=$($OD -d $f | grep -c 'lui	zero,0xa70c5' || true); a=$($OD -d $f | grep -cE '	amo[a-z]+\.w' || true); [ "$m $a" = "0 0" ] || { echo "$f: $m marks, $a amo: it would need the kernel or the firmware"; exit 1; }; done
echo "Andes' instructions in these functions: $("$D"/tc/riscv32-buildroot-linux-musl/bin/objdump -d g?.1.o | grep -cE '\.insn.*0x[0-9a-f]+5b|	[0-9a-f]{7}b +	\.(insn|word)')"
for f in forms-O0 forms-O2 forms-O0-lrsc forms-O2-lrsc cpp $(printf "nds%s " $SEEDS); do (r=0; x=$($Q ./$f.t ${f:+$( [ "${f#nds}" = "$f" ] || echo 60)} 2>&1) || r=$?; echo "$f: $x$([ $r = 0 ] || echo " EXIT $r")") & done; wait
echo "(stress*.t and cpp-andes.t: on the board or a whole system in QEMU; qemu-riscv32 really runs threads at the same time)"
