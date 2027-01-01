/* fw.S: start and trap entry of the machine-mode firmware (fw.c). One hart. */
    .section .text.start
    .globl _start
_start:
    csrw mie, zero
    csrci mstatus, 8
#ifdef BOARD
    li t0, 0x103            /* mcache_ctl: I and D cache on, S-mode may write lines back (CCTL_SUEN) */
    csrw 0x7ca, t0
#endif
    la sp, __stack_top
    la t0, __bss_start
    la t1, __bss_end
1:  bgeu t0, t1, 2f
    sw zero, 0(t0)
    addi t0, t0, 4
    j 1b
2:  csrw mscratch, sp
    la t0, trap_entry
    csrw mtvec, t0
    call fw_main            /* (a0, a1: the hart, the device tree) */
    .balign 4
trap_entry:
    csrrw sp, mscratch, sp
    addi sp, sp, -144
    sw zero, 0(sp)          /* (x0 as an operand is 0, not what the stack had) */
    sw x1, 4(sp)
    sw x3, 12(sp)
    sw x4, 16(sp)
    sw x5, 20(sp)
    sw x6, 24(sp)
    sw x7, 28(sp)
    sw x8, 32(sp)
    sw x9, 36(sp)
    sw x10, 40(sp)
    sw x11, 44(sp)
    sw x12, 48(sp)
    sw x13, 52(sp)
    sw x14, 56(sp)
    sw x15, 60(sp)
    sw x16, 64(sp)
    sw x17, 68(sp)
    sw x18, 72(sp)
    sw x19, 76(sp)
    sw x20, 80(sp)
    sw x21, 84(sp)
    sw x22, 88(sp)
    sw x23, 92(sp)
    sw x24, 96(sp)
    sw x25, 100(sp)
    sw x26, 104(sp)
    sw x27, 108(sp)
    sw x28, 112(sp)
    sw x29, 116(sp)
    sw x30, 120(sp)
    sw x31, 124(sp)
    csrr t0, mscratch
    sw t0, 8(sp)
    csrr t1, mepc
    sw t1, 128(sp)
    csrr t2, mstatus
    sw t2, 132(sp)
    addi t0, sp, 144
    csrw mscratch, t0
    mv a0, sp
    call trap
    .globl leave
leave:
    lw t1, 128(sp)
    csrw mepc, t1
    lw t2, 132(sp)
    csrw mstatus, t2
    lw x1, 4(sp)
    lw x3, 12(sp)
    lw x4, 16(sp)
    lw x5, 20(sp)
    lw x6, 24(sp)
    lw x7, 28(sp)
    lw x8, 32(sp)
    lw x9, 36(sp)
    lw x10, 40(sp)
    lw x11, 44(sp)
    lw x12, 48(sp)
    lw x13, 52(sp)
    lw x14, 56(sp)
    lw x15, 60(sp)
    lw x16, 64(sp)
    lw x17, 68(sp)
    lw x18, 72(sp)
    lw x19, 76(sp)
    lw x20, 80(sp)
    lw x21, 84(sp)
    lw x22, 88(sp)
    lw x23, 92(sp)
    lw x24, 96(sp)
    lw x25, 100(sp)
    lw x26, 104(sp)
    lw x27, 108(sp)
    lw x28, 112(sp)
    lw x29, 116(sp)
    lw x30, 120(sp)
    lw x31, 124(sp)
    lw sp, 8(sp)
    mret
/* int guest_load(u32 addr, u32 *out, int halves) / guest_store(u32 addr, u32 val): as the interrupted program would; 0, or the cause of its fault (mtval: where) */
    .balign 4
    .globl guest_load
guest_load:
    la t0, 9f
    csrrw t1, mtvec, t0
    li t2, 0x20000          /* MPRV */
    bnez a2, 1f
    csrs mstatus, t2
    lw a3, 0(a0)
    csrc mstatus, t2
    j 2f
1:  li t2, 0xa0000          /* MPRV, MXR: an instruction */
    csrs mstatus, t2
    lhu a3, 0(a0)
    lhu a4, 2(a0)
    csrc mstatus, t2
    slli a4, a4, 16
    or a3, a3, a4
2:  sw a3, 0(a1)
    csrw mtvec, t1
    li a0, 0
    ret
    .balign 4
    .globl guest_store
guest_store:
    la t0, 9f
    csrrw t1, mtvec, t0
    li t2, 0x20000
    csrs mstatus, t2
    sw a1, 0(a0)
    csrc mstatus, t2
    csrw mtvec, t1
    li a0, 0
    ret
    .balign 4
9:  csrc mstatus, t2
    csrw mtvec, t1
    csrr a0, mcause
    ret
