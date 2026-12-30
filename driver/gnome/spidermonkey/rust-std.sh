#!/bin/bash
# rust-std.sh RUST CC: Rust's library for 32-bit RISC-V Linux (nobody offers it ready made), built from its source and put into RUST, a folder with rustc, cargo and rust-src (1.101 was used). CC: the cross compiler
export PATH=$1/bin:$PATH RUSTC_BOOTSTRAP=1 CARGO_TARGET_RISCV32GC_UNKNOWN_LINUX_GNU_LINKER=$2 T=riscv32gc-unknown-linux-gnu; R=$1/lib/rustlib/$T/lib; W=$(mktemp -d); mkdir -p "$R" "$W/src"; cd "$W" || exit
printf '[package]\nname="t"\nversion="0.1.0"\nedition="2021"\n' > Cargo.toml; echo 'fn main(){println!("ok");}' > src/main.rs
RUSTFLAGS="-C embed-bitcode=yes" cargo build --release -Zbuild-std=std,panic_unwind,test --target $T || exit
find target/$T -name '*.rlib' ! -name 'libt-*' ! -name 'libpanic_abort-*' -exec cp {} "$R/" \;
x=; for c in alloc core; do x="$x --extern $c=$(ls "$R"/lib$c-*.rlib)"; done		# (cargo builds panic_abort for unwinding; it has to be built for aborting)
rustc -Zunstable-options --edition 2024 --crate-type rlib --crate-name panic_abort -O -C panic=abort -C embed-bitcode=yes -Zforce-unstable-if-unmarked -C metadata=tg -C extra-filename=-tg --target $T $x --out-dir "$R" "$1/lib/rustlib/src/rust/library/panic_abort/src/lib.rs" || exit
for m in abort unwind; do rustc -C panic=$m -C lto -O --target $T -C linker="$2" -o p src/main.rs || exit; done; rm -rf "$W"; echo "the library is in $R"
