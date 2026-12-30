#!/bin/bash
# build.sh FIREFOX_140_SOURCE RUST HOST_DIR OUT CBINDGEN: SpiderMonkey for 32-bit RISC-V, without a JIT (there is none for it). HOST_DIR: Buildroot's host/ (compiler, zlib in its sysroot). First: rust-std.sh, and riscv32.patch in the source
S=$1 RUST=$2 G=$3/bin/riscv32-linux OUT=$4; mkdir -p "$OUT/state"
cat > "$OUT/mozconfig" <<M
ac_add_options --enable-project=js
ac_add_options --target=riscv32-unknown-linux-gnu
ac_add_options --disable-bootstrap
ac_add_options --disable-jit
ac_add_options --disable-tests
ac_add_options --disable-debug
ac_add_options --disable-debug-symbols
ac_add_options --enable-optimize
ac_add_options --disable-jemalloc
ac_add_options --with-intl-api
mk_add_options MOZ_OBJDIR=$OUT/obj
export CC=$G-gcc
export CXX=$G-g++
export HOST_CC=gcc
export HOST_CXX=g++
export AR=$G-ar
export LLVM_OBJDUMP=$G-objdump
export LDFLAGS=-latomic
export RUSTC_BOOTSTRAP=1
export CARGO_TARGET_RISCV32GC_UNKNOWN_LINUX_GNU_LINKER=$G-gcc
export CBINDGEN=$5
M
export PATH=$RUST/bin:$PATH MOZCONFIG=$OUT/mozconfig MACH_BUILD_PYTHON_NATIVE_PACKAGE_SOURCE=none MOZBUILD_STATE_PATH=$OUT/state MACH_NO_TERMINAL_FOOTER=1
cd "$S" && python3 ./mach build -j"${J:-6}"		# (ends with an error of the style check when the source was unpacked without its tests: the library and the shell are there by then)
ls -l "$OUT"/obj/dist/bin/{js,libmozjs-140.so}
