// SPDX-License-Identifier: MIT
//! Stands in for the crate `libseccomp` on 32-bit RISC-V, which the C library libseccomp does not know. Only what glycin uses: a list of
//! system calls that are refused, each with at most one condition, written out as the kernel's filter program.
use std::{fmt, io::Write, os::fd::AsFd};

pub mod error {
    #[derive(Debug, Clone, PartialEq, Eq)]
    pub struct SeccompError(pub(crate) String);
}
use error::SeccompError;
impl fmt::Display for SeccompError { fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result { f.write_str(&self.0) } }
impl std::error::Error for SeccompError {}
type Result<T> = std::result::Result<T, SeccompError>;
fn bad<T>(s: &str) -> Result<T> { Err(SeccompError(s.into())) }

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ScmpAction { Allow, Errno(i32) }
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ScmpArch { Native }
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ScmpCompareOp { NotEqual, Equal, MaskedEqual(u64) }
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ScmpArgCompare { arg: u32, op: ScmpCompareOp, value: u64 }
impl ScmpArgCompare { pub const fn new(arg: u32, op: ScmpCompareOp, value: u64) -> Self { Self { arg, op, value } } }

/// The numbers of asm-generic/unistd.h; -1: this machine never had it, so there is nothing to refuse.
const CALLS: &[(&str, i32)] = &[
    ("ioctl", 29), ("umount2", 39), ("mount", 40), ("pivot_root", 41), ("chroot", 51), ("quotactl", 60), ("acct", 89), ("personality", 92), ("unshare", 97), ("syslog", 116),
    ("add_key", 217), ("request_key", 218), ("keyctl", 219), ("clone", 220), ("mbind", 235), ("get_mempolicy", 236), ("set_mempolicy", 237), ("migrate_pages", 238), ("move_pages", 239),
    ("perf_event_open", 241), ("setns", 268), ("open_tree", 428), ("move_mount", 429), ("fsopen", 430), ("fsconfig", 431), ("fsmount", 432), ("fspick", 433), ("clone3", 435), ("mount_setattr", 442),
    ("uselib", -1), ("umount", -1),
];
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ScmpSyscall(i32);
impl From<i32> for ScmpSyscall { fn from(n: i32) -> Self { Self(n) } }
impl ScmpSyscall {
    pub fn from_name(name: &str) -> Result<Self> { CALLS.iter().find(|c| c.0 == name).map_or_else(|| bad(&format!("no number for the system call {name}")), |c| Ok(Self(c.1))) }
    pub fn get_name(self) -> Result<String> { CALLS.iter().find(|c| c.1 == self.0 && self.0 >= 0).map_or_else(|| bad("a system call without a name here"), |c| Ok(c.0.into())) }
}

const RISCV32: u32 = 0x4000_00f3; // AUDIT_ARCH_RISCV32
const LOAD: u16 = 0x20; const AND: u16 = 0x54; const JEQ: u16 = 0x15; const RET: u16 = 0x06;
const ALLOW: u32 = 0x7fff_0000; const ERRNO: u32 = 0x0005_0000; const KILL: u32 = 0x8000_0000;
/// The program: struct sock_filter {code, jt, jf, k}, over struct seccomp_data {nr, arch, instruction_pointer, args[6]}.
#[derive(Debug)]
pub struct ScmpFilterContext { code: Vec<(u16, u8, u8, u32)> }
impl ScmpFilterContext {
    pub fn new(other: ScmpAction) -> Result<Self> {
        if other != ScmpAction::Allow { return bad("only lists of what is refused"); }
        Ok(Self { code: vec![(LOAD, 0, 0, 4), (JEQ, 1, 0, RISCV32), (RET, 0, 0, KILL), (LOAD, 0, 0, 0)] })
    }
    pub fn add_rule_conditional(&mut self, action: ScmpAction, call: ScmpSyscall, when: &[ScmpArgCompare]) -> Result<()> {
        let ScmpAction::Errno(e @ 1..=4095) = action else { return bad("a rule can only give an error number"); };
        if call.0 < 0 { return Ok(()); }
        let (nr, ret) = (call.0 as u32, (RET, 0, 0, ERRNO | e as u32));
        match when {
            [] => self.code.extend([(JEQ, 0, 1, nr), ret]),
            [c] => {
                let (mask, equal) = match c.op { ScmpCompareOp::NotEqual => (u64::from(u32::MAX), false), ScmpCompareOp::Equal => (u64::from(u32::MAX), true), ScmpCompareOp::MaskedEqual(m) => (m, true) };
                // (arguments have 32 bits on this machine)
                if c.arg > 5 || mask > u64::from(u32::MAX) || c.value > u64::from(u32::MAX) { return bad("a condition that does not fit"); }
                self.code.extend([(JEQ, 0, 5, nr), (LOAD, 0, 0, 16 + 8 * c.arg), (AND, 0, 0, mask as u32), if equal { (JEQ, 0, 1, c.value as u32) } else { (JEQ, 1, 0, c.value as u32) }, ret, (LOAD, 0, 0, 0)]);
            }
            _ => return bad("only one condition for a rule"),
        }
        Ok(())
    }
    pub fn export_bpf(&self, fd: impl AsFd) -> Result<()> {
        let mut out = Vec::new();
        for (c, t, f, k) in self.code.iter().chain(&[(RET, 0, 0, ALLOW)]) { out.extend(c.to_ne_bytes()); out.extend([*t, *f]); out.extend(k.to_ne_bytes()); }
        let e = |x: std::io::Error| SeccompError(x.to_string());
        std::fs::File::from(fd.as_fd().try_clone_to_owned().map_err(e)?).write_all(&out).map_err(e)
    }
}
