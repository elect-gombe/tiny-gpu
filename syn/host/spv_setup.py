"""The program between a vertex and a pixel shader, as a driver makes it: a SPIR-V compute shader (text for tools/spv/spirv.py) that turns a pair of triangles' four
vertex records into the rasterizer's record of 64 words with 28 numbers a triangle (band_ctl.sv, CTRL bits 4 and 5) and its line of the y table. A thread does a pair.

Buffers: 0 vertex records, 1 four indices a pair (v0 v1 v2 + v0 v2 v3; one triangle: v3 = v0), 2 records, 3 y table (two words a pair; the second is not written),
4 the pixel shader's constant memory (a derived number of a triangle is the word at an address made of its flat inputs).
A pair without a pixel's centre in its box gets no record, only a line of the table that says so.
Push constants: 8, 12 (vertex records without a depth, spv.link's "depth"): b, a of depth = b / w + a (floats, in the units in which the pixel shader wants it: times and plus as info["scaled"] has it for plane 0);
0 first class of depth (int), 4 its scale: class = (depth - first) << scale >> 12 (run_setup.py, depth_class)."""
import functools
import struct

W, H, NOLINES = 320, 240, 0x80007FFF


class B:
    """writes SPIR-V a value at a time; a value: (its name, its type)"""
    def __init__(self):
        self.n, self.body, self.const, self.made = 0, [], [], {}

    def op(self, t, o, *a):
        self.n += 1; r = f"%x{self.n}"; self.body.append(f"{r} = {o} %{t} " + " ".join(x[0] if isinstance(x, tuple) else str(x) for x in a)); return (r, t)

    def lit(self, t, v):
        if (t, v) not in self.made:
            r = f"%c{len(self.made)}"; self.made[t, v] = (r, t); self.const.append(f"{r} = OpConstant %{t} {v!r}")
        return self.made[t, v]

    f = lambda s, v: s.lit("float", float(v))
    u = lambda s, v: s.lit("uint", int(v))
    i = lambda s, v: s.lit("int", int(v))

    def bi(self, a, b, f, i):
        if not isinstance(b, tuple):
            b = self.lit(a[1], float(b) if a[1] == "float" else int(b))
        return self.op(a[1], f if a[1] == "float" else i, a, b)

    add = lambda s, a, b: s.bi(a, b, "OpFAdd", "OpIAdd")
    sub = lambda s, a, b: s.bi(a, b, "OpFSub", "OpISub")
    mul = lambda s, a, b: s.bi(a, b, "OpFMul", "OpIMul")
    and_ = lambda s, a, b: s.bi(a, b, None, "OpBitwiseAnd")
    or_ = lambda s, a, b: s.bi(a, b, None, "OpBitwiseOr")
    shl = lambda s, a, b: s.bi(a, b, None, "OpShiftLeftLogical")
    shr = lambda s, a, b: s.bi(a, b, None, "OpShiftRightLogical")
    sar = lambda s, a, b: s.bi(a, b, None, "OpShiftRightArithmetic")
    cast = lambda s, t, a: a if a[1] == t else s.op(t, "OpBitcast", a)
    toint = lambda s, a: s.op("int", "OpConvertFToS", a)
    tofloat = lambda s, a: s.op("float", "OpConvertSToF", a)
    ext = lambda s, t, name, *a: s.op(t, "OpExtInst", "%glsl", name, *a)
    sel = lambda s, c, a, b: s.op(a[1], "OpSelect", c, a, b)
    def near(self, a):
        """the nearest whole number to a, -65536 .. 65535 -> (as an int, as a float): 1.5 * 2^17 + a has it in its bits (18-bit numbers have no more behind it; those of 24 round down)"""
        m = self.add(a, 196608.0); return self.sub(self.cast("int", self.shr(self.cast("uint", m), 6)), 0x48400000 >> 6), self.sub(m, 196608.0)

    lt = lambda s, a, b: s.op("bool", "OpFOrdLessThan" if a[1] == "float" else "OpSLessThan", a, b)

    def load(self, buf, at):
        p = self.op("ps", "OpAccessChain", f"%b{buf}", self.i(0), at); return self.op("uint", "OpLoad", p)

    def loadf(self, buf, at):
        """a word that is a number: a buffer of floats at the same binding (so it goes into an FP register at once, and from there back to memory)"""
        p = self.op("pf", "OpAccessChain", f"%f{buf}", self.i(0), at); return self.op("float", "OpLoad", p)

    def store(self, buf, at, v):
        p = self.op("pf", "OpAccessChain", f"%f{buf}", self.i(0), at) if v[1] == "float" else self.op("ps", "OpAccessChain", f"%b{buf}", self.i(0), at); self.body.append(f"OpStore {p[0]} {(v if v[1] == 'float' else self.cast('uint', v))[0]}")


def program(outputs, record, varyings, derived, scaled=(), count=28, slots=False, affine=(), direct=False, cull=False, tile=False):
    """outputs, record: the vertex shader's (Shader.info); varyings, derived, scaled: the pixel shader's -> SPIR-V assembly
    slots: the records are made in the 20K's shared memory (dmem_sd.sv, rec4): buffer 1 has a pair's four indices where buffer 2 has its record (the unit's DMA puts them there), the halves of
    a record lie the other way round where the pair's number is odd, and buffer 5 (buffer 2 + 48 bytes) is written last: word 12, with bit 16: finished, or only bit 17: no record"""
    # affine: outputs (location, component), divided by w, that are a plain linear function of the vertex's place in the world (a place in a shadow map, fog's height): output / w = c + cx * x + cy * y + cw / w
    # with the same four numbers for the whole launch, x and y in 1/16 pixel. The driver gives them (push constants from byte 16 on, four floats each, scaled as the pixel shader wants the output; c for x and y + 2^15);
    # the vertex shader has no such output. So the planes need neither the corners nor the edges.
    # tile: the y table's word has the pair's columns, too (TILE)
    # cull: triangles that show their back are not drawn: no record where both do, else that one gets no area (its second corner, or v3, is v0)
    # direct: buffer 1 has the places of the vertices' records in buffer 0, in halfwords, not their numbers
    b = B(); affine = [(v["location"], v["component"]) for v in varyings if v["kind"] == "perspective" and (v["location"], v["component"]) in affine]; at = {(o["builtin"], o["component"]) if o["builtin"] else (o["location"], o["component"]): o["word"] for o in outputs}
    g = b.op("ps_in", "OpAccessChain", "%gid", b.u(0)); k = b.op("uint", "OpLoad", g); p4 = b.shl(k, 6 if slots else 2); vb = [b.load(1, b.add(p4, i) if i else p4) for i in range(4)]; vb = vb if direct else [b.mul(x, record // 4) for x in vb]; at = {k: x * 2 if direct else x for k, x in at.items()}
    get = lambda i, w: b.load(0, b.add(vb[i], w) if w else vb[i]); flo = lambda i, key: b.loadf(0, b.add(vb[i], at[key]) if at[key] else vb[i])
    early = ("Screen", 0) in at; bias = 0x80008000          # (the vertex shader has done what is the same for all triangles of a vertex: "screen" in its state)
    rw = [flo(i, ("Screen", 2)) if early else b.op("float", "OpFDiv", b.f(1), flo(i, ("Position", 3))) for i in range(4)]
    # the screen, 12.4
    if early:                                               # (x, y + 2^15 of 16 bits: never negative)
        xy = [get(i, at["Screen", 0]) for i in range(4)]; up = [b.op("uint", "OpBitwiseXor", x, b.u(bias)) for x in xy]; sx, sy = [b.cast("int", b.and_(x, 0xFFFF)) for x in up], [b.cast("int", b.shr(x, 16)) for x in up]
    else:
        (sx, hx), (sy, hy) = (zip(*(b.near(b.add(b.mul(b.mul(flo(i, ("Position", c)), rw[i]), 8 * n), 8 * n)) for i in range(4))) for c, n in ((0, W), (1, H)))
        xy = [b.cast("uint", b.or_(b.and_(sx[i], 0xFFFF), b.shl(sy[i], 16))) for i in range(4)]
    r0 = p4 if slots else b.shl(k, 6); half = b.and_(b.shl(k, 5), 32) if slots else None; first_half, second_half = (b.add(r0, half), b.add(b.sub(r0, half), 32)) if slots else (r0, r0)
    def put(w, v):
        r, w = (second_half, w - 32) if slots and w > 31 else (first_half, w); b.store(2, b.add(r, w) if w else r, v)
    # a pair whose box has no pixel's centre on the screen: only its line of the y table (no lines), no record
    mm = lambda o, s: b.ext("int", o, b.ext("int", o, s[0], s[1]), b.ext("int", o, s[2], s[3])); up16 = lambda x: b.add(x, 32768) if early else x
    ends = ([b.sar(b.shl(b.cast("int", x), 16), 16) for x in xy], [b.sar(b.cast("int", x), 16) for x in xy]) if early else (sx, sy); (x0, x1), (y0, y1) = ((up16(mm("SMin", s)), up16(mm("SMax", s))) for s in ends)      # (of 16 signed bits: one instruction each)
    if early:                                               # out: the first pixel's centre behind the last one or the screen's end, the last one before its start
        cut = [(b.and_(b.add(lo, 7), 0x1FFF0), b.and_(b.sub(hi, 8), 0x1FFF0), 32768 + 16 * n) for lo, hi, n in ((x0, x1, W), (y0, y1, H))]
        none = [q for lo, hi, n in cut for q in (b.lt(hi, lo), b.lt(hi, b.i(32768)), b.op("bool", "OpSLessThanEqual", b.i(n), lo))]
    else:
        none = [b.lt(b.ext("int", "SMin", b.sar(b.sub(hi, 8), 4), b.i(n - 1)), b.ext("int", "SMax", b.sar(b.add(lo, 7), 4), b.i(0))) for lo, hi, n in ((x0, x1, W), (y0, y1, H))]
    X, Y = ([None] + [b.sub(s[i], s[0]) for i in (1, 2, 3)] for s in (sx, sy)); sign = [b.sub(b.mul(X[p], Y[q]), b.mul(Y[p], X[q])) for p, q in ((1, 2), (2, 3))]
    if cull:
        back = [b.op("bool", "OpSLessThanEqual", s, b.i(0)) for s in sign]; none.append(b.op("bool", "OpLogicalAnd", *back))
    c = functools.reduce(lambda x, y: b.op("bool", "OpLogicalOr", x, y), none)[0]; b.body += ["OpSelectionMerge %seen None", f"OpBranchConditional {c} %empty %seen", "%empty = OpLabel"]
    b.store(3, b.shl(k, 1), b.u(NOLINES)); slots and b.store(5, first_half, b.u(1 << 17)); b.body += ["OpReturn", "%seen = OpLabel"]
    for i in range(4):
        put(13 + i, b.sel(back[i // 2], xy[0], xy[i]) if cull and i in (1, 3) else xy[i])
    tri = []
    hx, hy = ([b.op("float", "OpConvertUToF", b.cast("uint", x)) for x in s] for s in (sx, sy)) if early else (hx, hy); fx, fy = ([None] + [b.sub(x, s[0]) for x in s[1:]] for s in (hx, hy))
    for area, (p, q) in zip(sign, ((1, 2), (2, 3))):
        r = b.op("float", "OpFDiv", b.f(1), b.tofloat(area)); tri.append((p, q, *(b.mul(x, r) for x in (fy[q], fy[p], fx[p], fx[q]))))
    word = lambda t, n: 20 + 16 * t + n if n > 11 else n if t == 0 else 29 if n == 11 else 17 + n
    num = lambda x: struct.unpack("<f", struct.pack("<I", int(x)))[0]; did = {(o["builtin"], o["component"]) if o["builtin"] else (o["location"], o["component"]): o["scaled"] for o in outputs if "scaled" in o}      # (done once a vertex)
    did_ = {0 if k == ("Screen", 1) else next(v["tri"] for v in varyings if (v["location"], v["component"]) == k) for k in did}; made = ("Position", 2) not in at and ("Screen", 1) not in at; did.update({("Screen", 1): next(((m, s) for k, m, s, *w in scaled if k == 0), (0x3F800000, 0))} if made else {}); did_ |= {0} if made else set(); scale = {k: (num(m), s if isinstance(s, tuple) else num(s), bool(w)) for k, m, s, *w in scaled if k not in did_}; scale.update({v["tri"]: (None, did[v["location"], v["component"]][2], v["kind"] == "perspective") for v in varyings if len(did.get((v["location"], v["component"]), ())) == 3})      # (times the number already, the summand not)
    def summand(e):
        """a number that the pixel shader's constant memory has, times others: ("expr", "FMUL", ("c", byte), ("f", 32 bits))"""
        return b.mul(summand(e[2]), summand(e[3])) if e[:2] == ("expr", "FMUL") else b.loadf(4, b.u(e[1] // 4)) if e[0] == "c" else b.f(num(e[1])) if e[0] == "f" else {}[e]
    def plane(n, a, need=True):
        """a: at the four vertices -> the first one's value and the steps for 1 / 16 pixel, of both triangles; times a number, plus a number, where the pixel shader wants them so"""
        m, s, w = scale.pop(n, (None, None, False)); s = summand(s) if isinstance(s, tuple) else s; by = lambda x: x if m is None else b.mul(x, m)
        if w:                                               # (a / w * m + s / w: at the four vertices)
            a = [b.add(by(x), b.mul(r, s)) if s else by(x) for x, r in zip(a, rw)]; m = s = None
        d = [None] + [b.sub(a[i], a[0]) for i in (1, 2, 3)]; first = by(a[0]) if not s else b.add(by(a[0]), s)
        step = [(by(b.sub(b.mul(d[p], yq), b.mul(d[q], yp))), by(b.sub(b.mul(d[q], xp), b.mul(d[p], xq)))) for p, q, yq, yp, xp, xq in tri]
        need and give(n, first, step); return step
    def give(n, first, step):
        for t, (x, y) in enumerate(step):
            put(word(t, n), first); put(word(t, n + 1), x); put(word(t, n + 2), y)
    pushf = lambda j: b.op("float", "OpLoad", b.op("ppf", "OpAccessChain", "%push", b.i(j)))
    zb, za = (pushf(j) for j in (2, 3)) if made else (None, None)
    z = [b.add(b.mul(rw[i], zb), za) if made else flo(i, ("Screen", 1)) if early else b.mul(flo(i, ("Position", 2)), rw[i]) for i in range(1 if made else 4)]; flat = {}
    if made:                                                # (the depth's plane is that of 1 / w times a number)
        srw = plane(3, rw, any(v["kind"] == "perspective" for v in varyings)); give(0, z[0], [(b.mul(x, zb), b.mul(y, zb)) for x, y in srw])
    else:
        plane(0, z); srw = plane(3, rw)
    for v in varyings:
        key = v["location"], v["component"]
        if v["kind"] == "flat":
            flat[v["tri"]] = x = get(0, at[key]); put(word(0, v["tri"]), x); put(word(1, v["tri"]), x)
        else:
            if key in affine:
                assert early and key not in at; scale.pop(v["tri"], 0); j = 4 + 4 * list(affine).index(key); cx, cy, cw, c = (pushf(j + i) for i in range(4))
                give(v["tri"], b.add(b.mul(rw[0], cw), b.add(b.mul(hy[0], cy), b.add(b.mul(hx[0], cx), c))), [(b.add(b.mul(x, cw), cx), b.add(b.mul(y, cw), cy)) for x, y in srw]); continue
            a = [flo(i, key) for i in range(4)]; plane(v["tri"], [b.mul(x, r) for x, r in zip(a, rw)] if v["kind"] == "perspective" and not early else a)
    assert not scale, "a scaled plane that is not a varying's"
    OPS = {"ADD": b.add, "SUB": b.sub, "AND": b.and_, "OR": b.or_, "SHL": b.shl, "SHR": b.shr, "MUL": b.mul}
    def tree(e):
        if e[0] == "expr":
            x, y = tree(e[2]), tree(e[3]); return OPS[e[1]](x, y)
        return flat[e[1]] if e[0] == "t" else b.u(e[1]) if e[0] == "i" else {}[e[0]]      # (a number of the constant memory: not here yet)
    for n, e in derived:
        x = b.load(4, b.shr(tree(e), 2)); put(word(0, n), x); put(word(1, n), x)
    zm, zs = map(num, did.get(("Screen", 1), (0x3F800000, 0))); assert zm > 0; low = lambda o, z: b.ext("float", o, b.ext("float", o, z[0], z[1]), b.ext("float", o, z[2], z[3]))
    zl = b.add(b.mul(low("FMax", rw), zb), za) if made else low("FMin", z)      # (made: b < 0, the nearest is at the largest 1 / w)
    zl = zl if zm == 65535 else b.mul(zl, 65535 / zm); lo, _ = b.near(b.add(zl, -zs * 65535 / zm) if zs else zl)
    neg = lambda s, bit: b.and_(b.shr(b.cast("uint", s), 31 - bit), 1 << bit)
    w12 = b.and_(b.cast("uint", b.sub(lo, 32770)), 0xFFFF); w12 = w12 if cull else b.or_(b.or_(w12, neg(sign[0], 31)), neg(sign[1], 30))
    slots or put(12, w12)
    zc, zs = (b.op("int", "OpLoad", b.op("pp", "OpAccessChain", "%push", b.i(j))) for j in (0, 1)); cl = b.shr(b.cast("uint", b.and_(b.op("int", "OpShiftLeftLogical", b.sub(lo, zc), zs), 0xFFFF)), 12)
    if tile:                                                # (band_ctl.sv, size bit 17: tiles of 64 pixels instead of lines)
        part = lambda y, x: b.or_(b.and_(b.cast("uint", y), 0xFC00), b.and_(b.shr(b.cast("uint", x), 6), 0x3F0))
        w3 = b.or_(part(y0, x0), b.shl(b.or_(part(b.sub(y1, 8), b.sub(x1, 8)), cl), 16)); b.store(3, b.shl(k, 1), b.op("uint", "OpBitwiseXor", w3, b.u(0x82008200)) if early else w3)
    else: b.store(3, b.shl(k, 1), b.or_(b.and_(b.cast("uint", b.sub(y0, 32768) if early else y0), 0xFFFF), b.shl(b.or_(b.and_(b.cast("uint", b.sub(y1, 32776 if early else 8)), 0xFFF0), cl), 16)))
    slots and b.store(5, first_half, b.or_(w12, 1 << 16)); nb = 6 if slots else 5
    bufs = "\n".join(f"OpDecorate %b{j} DescriptorSet 0\nOpDecorate %b{j} Binding {j}" for j in range(nb)) + "".join(f"\nOpDecorate %f{j} DescriptorSet 0\nOpDecorate %f{j} Binding {j}" for j in (0, 2, 4)); vars_ = "\n".join(f"%b{j} = OpVariable %pB{'h' * (not j)} StorageBuffer" for j in range(nb)) + "".join(f"\n%f{j} = OpVariable %pBf{'h' * (not j)} StorageBuffer" for j in (0, 2, 4))
    na = 4 * len(affine); dec = "".join(f"OpMemberDecorate %P {4 + j} Offset {16 + 4 * j}\n" for j in range(na))
    return f"""OpCapability Shader
%glsl = OpExtInstImport "GLSL.std.450"
OpMemoryModel Logical GLSL450
OpEntryPoint GLCompute %main "main" %gid
OpExecutionMode %main LocalSize 1 1 1
OpDecorate %gid BuiltIn GlobalInvocationId
OpDecorate %rta ArrayStride 4
OpDecorate %rtah ArrayStride {2 if direct else 4}
OpDecorate %rtfh ArrayStride {2 if direct else 4}
OpMemberDecorate %Bh 0 Offset 0
OpDecorate %Bh Block
OpMemberDecorate %Bfh 0 Offset 0
OpDecorate %Bfh Block
OpMemberDecorate %B 0 Offset 0
OpDecorate %B Block
OpDecorate %rtf ArrayStride 4
OpMemberDecorate %Bf 0 Offset 0
OpDecorate %Bf Block
{bufs}
OpMemberDecorate %P 0 Offset 0
OpMemberDecorate %P 1 Offset 4
OpMemberDecorate %P 2 Offset 8
OpMemberDecorate %P 3 Offset 12
{dec}OpDecorate %P Block
%void = OpTypeVoid
%fn = OpTypeFunction %void
%float = OpTypeFloat 32
%uint = OpTypeInt 32 0
%int = OpTypeInt 32 1
%bool = OpTypeBool
%rta = OpTypeRuntimeArray %uint
%B = OpTypeStruct %rta
%pB = OpTypePointer StorageBuffer %B
%ps = OpTypePointer StorageBuffer %uint
%rtf = OpTypeRuntimeArray %float
%Bf = OpTypeStruct %rtf
%pBf = OpTypePointer StorageBuffer %Bf
%rtah = OpTypeRuntimeArray %uint
%Bh = OpTypeStruct %rtah
%pBh = OpTypePointer StorageBuffer %Bh
%rtfh = OpTypeRuntimeArray %float
%Bfh = OpTypeStruct %rtfh
%pBfh = OpTypePointer StorageBuffer %Bfh
%pf = OpTypePointer StorageBuffer %float
{vars_}
%P = OpTypeStruct %int %int %float %float{" %float" * na}
%ppf = OpTypePointer PushConstant %float
%pP = OpTypePointer PushConstant %P
%pp = OpTypePointer PushConstant %int
%push = OpVariable %pP PushConstant
%v3u = OpTypeVector %uint 3
%pi3 = OpTypePointer Input %v3u
%ps_in = OpTypePointer Input %uint
%gid = OpVariable %pi3 Input
""" + "\n".join(b.const) + "\n%main = OpFunction %void None %fn\n%l0 = OpLabel\n" + "\n".join(b.body) + "\nOpReturn\nOpFunctionEnd\n"


def skin_place(text):
    """skin.vert.spvasm with one output more: location 3, the vertex's place in the shadow map: three rows of a matrix (offset 144 of the uniform block, row-major mat4) times the world position"""
    def r(a, b):
        nonlocal text
        assert text.count(a) == 1, a; text = text.replace(a, b)
    r("%o_id %inst %pv", "%o_id %o_place %inst %pv"); r("OpDecorate %o_id Location 2\n", "OpDecorate %o_id Location 2\nOpDecorate %o_place Location 3\n")
    r("OpDecorate %U Block\n", "OpMemberDecorate %U 4 RowMajor\nOpMemberDecorate %U 4 Offset 144\nOpMemberDecorate %U 4 MatrixStride 16\nOpDecorate %U Block\n"); r("%U = OpTypeStruct %m4 %m4 %v3 %float", "%U = OpTypeStruct %m4 %m4 %v3 %float %m4")
    r("%o_id = OpVariable %pou Output\n", "%o_id = OpVariable %pou Output\n%po3 = OpTypePointer Output %v3\n%o_place = OpVariable %po3 Output\n")
    r("OpStore %o_id %78\n", "OpStore %o_id %78\n%80 = OpAccessChain %pum %u %i4\n%81 = OpLoad %m4 %80\n%82 = OpMatrixTimesVector %v4 %81 %49\n%83 = OpVectorShuffle %v3 %82 %82 0 1 2\nOpStore %o_place %83\n")
    return text
