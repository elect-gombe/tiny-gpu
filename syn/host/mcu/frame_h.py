# cmds.txt of run_spvf.py -> frame.h for frame.c
import sys
c = [l.split() for l in open(sys.argv[1])]; i = [k for k, x in enumerate(c) if x[0] == "i"]; one = lambda k: next(int(x[1], 16) for x in c if x[0] == k); r = [x for x in c[:i[0]] if len(x) == 2 and len(x[0]) == 2]
print(f"#define LIST 0x{one('l'):x}\n#define PROG 0x{one('p'):x}\n#define COUNT 0x{next(int(x[1], 16) for x in c[i[1]:] if x[0] == '01'):x}\nstatic const u32 regs[] = {{ {', '.join(f'0x{a}, 0x{b}' for a, b in r)} }};")
