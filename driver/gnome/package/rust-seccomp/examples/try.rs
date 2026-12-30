// SPDX-License-Identifier: MIT
//! In the guest: gives itself a filter made by this crate and asks for refused and for allowed calls.
use libseccomp::*;
unsafe extern "C" { fn syscall(n: i32, ...) -> i32; fn prctl(o: i32, ...) -> i32; }
#[repr(C)] struct Prog { len: u16, p: *const u8 }
fn call(n: i32, a: u32, b: u32) -> i32 { let r = unsafe { syscall(n, a, b, 0, 0, 0, 0) }; if r == -1 { -std::io::Error::last_os_error().raw_os_error().unwrap() } else { r } }
fn main() {
    let mut f = ScmpFilterContext::new(ScmpAction::Allow).unwrap();
    // (77: a number that the kernel itself would not give here; clone3 has to be "not there", 38, or the C library does not fall back to clone)
    let mut no = |n: &str, e, w: &[ScmpArgCompare]| f.add_rule_conditional(ScmpAction::Errno(e), ScmpSyscall::from_name(n).unwrap(), w).unwrap();
    for n in ["uselib", "umount", "syslog", "chroot", "mount", "perf_event_open", "mount_setattr"] { no(n, 77, &[]); }
    no("clone3", 38, &[]); no("ioctl", 77, &[ScmpArgCompare::new(1, ScmpCompareOp::MaskedEqual(0xffff_ffff), 0x5412)]); no("personality", 77, &[ScmpArgCompare::new(0, ScmpCompareOp::NotEqual, 0)]);
    no("clone", 77, &[ScmpArgCompare::new(0, ScmpCompareOp::MaskedEqual(0x1000_0000), 0x1000_0000)]);
    let p = std::env::temp_dir().join(format!("filter-{}", std::process::id())); f.export_bpf(std::fs::File::create(&p).unwrap()).unwrap(); let code = std::fs::read(&p).unwrap(); std::fs::remove_file(&p).unwrap();
    let g = Prog { len: (code.len() / 8) as u16, p: code.as_ptr() };
    assert_eq!(unsafe { prctl(38, 1, 0, 0, 0) }, 0); assert_eq!(unsafe { prctl(22, 2, &g as *const Prog) }, 0, "the kernel does not take the filter: {}", std::io::Error::last_os_error());
    let mut wrong = 0; let mut want = |what: &str, got: i32, ok: bool| { if !ok { wrong += 1; } println!("{} {what}: {got}", if ok { "right" } else { "WRONG" }); };
    for (n, k) in [("syslog", 116), ("chroot", 51), ("mount", 40), ("perf_event_open", 241), ("mount_setattr", 442)] { let r = call(k, 0, 0); want(n, r, r == -77); }
    let r = call(435, 0, 0); want("clone3", r, r == -38); let r = call(29, 99, 0x5412); want("ioctl, typing into the terminal", r, r == -77); let r = call(29, 99, 0x5413); want("another ioctl", r, r == -9);
    let r = call(92, 8, 0); want("personality 8", r, r == -77); let r = call(92, 0, 0); want("personality 0", r, r >= 0); let r = call(220, 0x1000_0000, 0); want("clone, own users", r, r == -77);
    let r = call(172, 0, 0); want("getpid", r, r == std::process::id() as i32); let t = std::thread::spawn(|| 5).join().unwrap(); want("a thread", t, t == 5);
    let o = std::process::Command::new("/bin/true").status().map_or(-1, |s| s.code().unwrap_or(-2)); want("a program", o, o == 0);
    println!("{wrong} wrong"); std::process::exit((wrong > 0) as i32);
}
