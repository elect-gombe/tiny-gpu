#!/bin/bash
# The kernel driver in a 32-bit RISC-V Linux on QEMU, all in one go:
#
#	test.sh [-s SEED] [-n ROUNDS] [-c SIMULATOR] [-w SIMULATOR] [test ..]
#
#	tests		basic chip chip0 oldgpu evict stress kill screen hang hang2 timer big bad narrow overlap old copy copy2 copy3 lost copyhang copyerr copytimer (no names: all of them, at the same time, about half a minute)
#	-s, -n		other random jobs; more of them (evict and stress; 1 is the usual number)
#	-c		and scenes 1, 2 and 3 of test_draw.c, each start of the GPU carried to the simulated circuit (Verilator, see ../run.sh) and compared with the same scene without Linux (some minutes; the simulator: syn/x138/vsim.sh DIR)
#	-w		the same with a GPU of 256 MB (vsim.sh DIR 26). With "none" as the test: only the scenes
#
# "old" is a driver with a mistake put in (the buffers' locks taken before the job's fence is signalled): right if the kernel's lock checker finds it.
# The kernel is built the first time (a few minutes), from Ubuntu's linux-source-6.8.0. Packages: qemu-system-misc opensbi gcc-riscv64-linux-gnu linux-source-6.8.0 flex bison bc.
# NOA="SOURCE BUILD HEADERS FILTER" FW=firmware: with a kernel for the board (driver/toolchain: linux-6.8-noa.patch; FILTER: the folder with `as`; the GPU's driver not built in) on a CPU where every A
# instruction raises an exception. One CPU and no lock checker there, so without "old"
# All that is made goes to $WORK (~/.cache/tinygpu-linux); each test's console: $WORK/out/NAME/log.
H=$(cd "$(dirname "$0")" && pwd); WORK=${WORK:-$HOME/.cache/tinygpu-linux}; O=$WORK/out; SEED=1 N=1 SIM= WIDE=
while getopts s:n:c:w: o; do case $o in s) SEED=$OPTARG;; n) N=$OPTARG;; c) SIM=$(realpath "$OPTARG");; w) WIDE=$(realpath "$OPTARG");; *) exit 2;; esac; done; shift $((OPTIND - 1))
TESTS=${*:-basic chip chip0 oldgpu evict stress kill screen hang hang2 timer big bad narrow overlap old copy copy2 copy3 lost copyhang copyerr copytimer}; S=$WORK/src K=$WORK/kernel HDR=$WORK/hdr; mkdir -p "$O"
[ -z "$NOA" ] || { read -r S K HDR F <<< "$NOA"; export TG_EXTRA="-B$F/"; TESTS=$(for t in $TESTS; do [ $t = old ] || echo -n "$t "; done); [ -f "$FW" ] || { echo "FW=firmware"; exit 2; }; }
export KCFLAGS=-D__data_racy=	# (a word that this source uses and does not define)
MK="make -s -C $WORK/src O=$WORK/kernel ARCH=riscv CROSS_COMPILE=riscv64-linux-gnu-"
exec 9> "$WORK/lock"; flock -n 9 || { echo "another test.sh is at work in $WORK"; exit 2; }

if [ -z "$NOA" ] && ! cmp -s "$H/kernel.config" "$WORK/built"; then
	echo "building the kernel (log: $WORK/kernel.log)"
	[ -e "$WORK/src/Makefile" ] || { tar=$(ls /usr/src/linux-source-6.8.0/*.tar.bz2 /usr/src/linux-source-6.8.0.tar.bz2 2> /dev/null | head -1); mkdir -p "$WORK/src" && tar xjf "$tar" -C "$WORK/src" --strip-components=1 && patch -s -p1 -d "$WORK/src" < "$H/rv32-syscalls.patch" || exit 2; }
	mkdir -p "$WORK/kernel"
	{ KCONFIG_ALLCONFIG=$H/kernel.config $MK allnoconfig && nice $MK -j"${J:-$(($(nproc) / 2 + 1))}" Image modules && $MK headers_install INSTALL_HDR_PATH="$WORK/hdr"; } > "$WORK/kernel.log" 2>&1 || { tail -5 "$WORK/kernel.log"; exit 2; }
	cp "$H/kernel.config" "$WORK/built"
fi
bash "$H/build.sh" "$S" "$K" "$HDR" "$O" > "$O/build.log" 2>&1 || { tail -20 "$O/build.log"; exit 2; }
w=$(grep -cE '(warning|error):' "$O/build.log"); echo "driver built for the fake GPU and for the real one: $w warnings"

if [[ " $TESTS " == *" old "* ]]; then
	rm -rf "$O/old"; cp -r "$O/fake" "$O/old"
	sed -i -e '/^	tg_job_free(job);.*after the signal/d' -e 's/^	dma_fence_signal(&job->fence);/	tg_job_free(job);\n&/' "$O/old/kernel/tinygpu_drv.c"
	cmp -s "$O/old/kernel/tinygpu_drv.c" "$O/fake/kernel/tinygpu_drv.c" && { echo "old: the mistake could not be put in"; exit 2; }
	KCFLAGS="$KCFLAGS -DTG_FAKE -DDMA_FAKE -DDMA_TOP=0xc0000000u" $MK M="$O/old/kernel" modules >> "$O/build.log" 2>&1 || exit 2
fi
vm() { bash "$H/run.sh" "$K" "$O" "$@"; }
one() {
	local d=/h/t_drv r
	case $1 in
	basic)	vm basic "" "$d basic" "$d bad $N $SEED";;
	chip)	DTB=big vm chip "" "$d chip $((20 * N))" "$d bad $N $((SEED + 7))" && vm chip8 "" "$d chip 5" "$d evict 60 $SEED";;
	chip0)	DTB=big vm chip0 "one_list=0" "$d chip $((20 * N))" "$d basic";;
	oldgpu)	vm oldgpu "fake_lists=0" "$d chip" "$d basic" "$d evict 60 $SEED";;
	evict)	vm evict "" "$d evict $((300 * N)) $SEED" "$d evict $((300 * N)) $((SEED + 100))" "$d evict $((300 * N)) $((SEED + 200))";;
	stress)	vm stress "fake_us=$((SEED % 3 * 150))" "$d stress $((100 * N)) $SEED";;
	kill)	vm kill "" "$d kill 0 $SEED";;
	screen)	vm screen "" "$d screen 0 $SEED";;
	hang)	vm hang "timeout_ms=1500" "$d hang";;
	hang2)	vm hang2 "timeout_ms=1000 fake_reset=1" "$d hang2" "$d evict 60 $SEED" && [ "$(grep -c 'the GPU was reset' "$O/hang2/log")" = 3 ];;
	timer)	vm timer "fake_irq=0" "$d basic" "$d evict 100 $SEED" "$d screen";;
	big)	DTB=big vm big "" "$d memory 261952" "$d basic" "$d evict $((60 * N)) $SEED" "$d screen" && [ "$(sed -n 's/.*evict: right.*up to \([0-9]*\) KB.*/\1/p' "$O/big/log")" -gt 200000 ];;
	bad)	DTB=big vm bad "" "$d bad $N $SEED" "$d stress 20 $SEED";;
	narrow)	DTB=narrow vm narrow "" "$d memory 8000" "$d evict 50 $SEED";;
	overlap) DTB=overlap vm overlap "" > /dev/null; r=$(grep -c 'memory-region is not free' "$O/overlap/log"); echo "== overlap: the driver refuses memory that the kernel uses: $r"; [ "$r" -gt 0 ] && grep -q 'ALL OVER' "$O/overlap/log";;
	copy)	DTB=big DMA='<test=20' vm copy "" "$d copy $((300 * N)) $SEED" "$d chip 5" "$d evict $((60 * N)) $SEED" && grep -q "^copies (7)" "$O/copy/log" && grep -q "halves, splits" "$O/copy/log";;	# (the copies' driver first; .. or last)
	copy3)	DTB=big DMA='<fake_no_split=1' vm copy3 "" "$d copy $((100 * N)) $SEED" "$d stress $((10 * N)) $SEED" "$d bad $N $SEED" && grep -q "merges, halves, with" "$O/copy3/log" && grep -q "^copies (7)" "$O/copy3/log";;	# (a split is two records)
	copy2)	DMA='>fake_no_half=1' vm copy2 "one_list=0" "$d copy $((200 * N)) $((SEED + 5))" "$d evict 60 $SEED" "$d kill 0 $SEED" && grep -q "^copies (3)" "$O/copy2/log";;	# (.. and a circuit without halves)
	lost)	DTB=big DMA='<fake_lose=2' vm lost "" "$d copy $((150 * N)) $SEED" "$d late";;
	copyhang) DTB=big DMA='<' vm copyhang "timeout_ms=700" "$d copyhang" "$d copy 60 $SEED" && [ "$(grep -c 'the DMA was stopped' "$O/copyhang/log")" = 3 ];;
	copyerr) DTB=big DMA='<' vm copyerr "" "$d copyerr" "$d copy 60 $SEED" && [ "$(grep -c 'a copy failed' "$O/copyerr/log")" = 3 ];;
	copytimer) DMA='<fake_lose=1' vm copytimer "fake_irq=0" "$d copy $((60 * N)) $SEED";;
	old)	KO=old vm oldorder "" "$d basic" > /dev/null; r=$(grep -c 'possible circular locking dependency' "$O/oldorder/log"); echo "== old: the lock checker finds the mistake $r times"; [ "$r" -gt 0 ];;
	wide*)	bash "$H/scene.sh" "$WORK/kernel" "$O" "$WIDE" "${1#widescene}" wide;;
	none)	;;
	scene*)	bash "$H/scene.sh" "$WORK/kernel" "$O" "$SIM" "${1#scene}";;
	*)	echo "no test $1"; false;;
	esac
}
export T=${T:-$((75 + 60 * N))}; [ -z "$SIM" ] || TESTS="$TESTS scene1 scene2 scene3"; [ -z "$WIDE" ] || TESTS="$TESTS widescene1 widescene2 widescene3"; [ -z "$SIM$WIDE" ] || { bash "$H/scene.sh" shaders "$O" || exit 2; }
bad=; declare -A p
for t in $TESTS; do (one "$t" > "$O/$t.txt" 2>&1; echo $? > "$O/$t.rc") 9>&- & p[$t]=$!; done
for t in $TESTS; do wait "${p[$t]}"; cat "$O/$t.txt"; [ "$(cat "$O/$t.rc")" = 0 ] || bad="$bad $t"; done
[ -z "$bad" ] && echo "ALL RIGHT: $TESTS" || { echo "FAILED:$bad (consoles: $O/NAME/log)"; exit 1; }
