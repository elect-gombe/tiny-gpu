# p2d.py TG_2D.C TG_WAITS.H : tg_2d's program with a short way for warps that are all of one kind (env TG_FAST: 0 as before, 2: VOTE + BRALL, 3: BRV)
import sys
def ed(f,l):
    t=open(f,newline='').read(); cr='\r\n' in t; t=t.replace('\r\n','\n')
    for a,b in l: assert t.count(a)==1,(a,t.count(a)); t=t.replace(a,b)
    open(f,'w',newline='').write(t)
ed(sys.argv[2],[
 ("if (op == 1) { const int l","if (op == 1 && ((lo >> 25 & 7) || (lo >> 24 & 1))) { const int l"),
 ("if (op == 15 || op == 1 ||","if (op == 15 || (op == 1 && (lo >> 25 & 7) == 7) ||")])
ed(sys.argv[1],[
 ("K_RGBA = 128 };","K_RGBA = 128, K_V565 = 1 << 14, K_VPLAIN = 1 << 15 };"),
 ("SOLID, FULL, BGRA };","SOLID, FULL, BGRA, FPLAIN, FSAME }; const int fast = getenv(\"TG_FAST\") ? atoi(getenv(\"TG_FAST\")) : 0;"),
 ("num(&a, T, N_SHIFT); rr(&a, ADD, C, C, T);\n\tgo(&a, BNZ, KIND, OTHER, END);","num(&a, T, N_SHIFT); rr(&a, ADD, C, C, T);\n\tif (fast > 1) { all(&a, KIND, FPLAIN, fast); ri(&a, SHL, T, KIND, 1); all(&a, T, FSAME, fast); }\n\tgo(&a, BNZ, KIND, OTHER, END);"),
 ("\tfor (int k = 0; k < a.nf; k++) {\n","""	if (fast > 1) {
		here(&a, FPLAIN); ri(&a, LD, C, C, 0); num(&a, Z, N_DEPTH);
		if (px) px4(&a, PK565, rgba ? SWAP : 0, OUT, C, 0); else abort();
		word(&a, 0x1210 | OUT << 18 | Z << 13, 0);
		here(&a, FSAME); rr(&a, SUB, C, C, X); ri(&a, AND, T, C, ~1u); ri(&a, LD, T, T, 0); ri(&a, SHL, C, C, 4); num(&a, Z, N_DEPTH); ri(&a, AND, C, C, 16); rr(&a, SHR, OUT, T, C); word(&a, 0x1210 | OUT << 18 | Z << 13, 0);
	}
	for (int k = 0; k < a.nf; k++) {
"""),
 ("\t\tif (a.fix[k].op < 0) {\n","\t\tif (a.fix[k].op < -1) { a.w[2 * at] = (a.fix[k].op == -3 ? 1u << 28 | 1 << 24 | (u32)a.fix[k].s << 18 : 1u << 28 | 1u << 25) | (l >> 8) << 12 | (l & 255); continue; }\n\t\tif (a.fix[k].op < 0) {\n"),
 ("static void here(struct as *a, int l)","static void all(struct as *a, int s, int l, int fast) { if (fast == 2) word(a, 2u << 28 | s << 18 | 31 << 13, 0); go(a, fast == 2 ? -2 : -3, s, l, 0); }	/* to l if bit 15 of s is set in every thread */\nstatic void here(struct as *a, int l)"),
 ("? K_OTHER | K_SAME565 : 0; v[N_SHIFT]","? K_OTHER | K_SAME565 | K_V565 : K_VPLAIN; v[N_SHIFT]")])
