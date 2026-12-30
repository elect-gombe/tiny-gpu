"""SPIR-V -> C++ for rt.h. One entry point; every function is inlined, blocks become labels, so that clang sees the whole shader and does the optimizing."""
import struct
from collections import namedtuple

import spirv
from spirv import Err

B = spirv.ENUM["BUILTIN"]; D = spirv.ENUM["DECO"]; SC = spirv.ENUM["CLASS"]
# the constant memory in bytes (docs/vulkan-shaders.md): push constants, what the driver writes for a draw or dispatch, descriptors of 16 bytes: address, bytes, width | height << 16, 0
PUSH, NWG, BASEV, BASEI, DATA, VBUF, DESC, DESCS = 0, 128, 140, 144, 148, 160, 192, 52
SR = "WGX WGY WGZ LIDX VERTEX INSTANCE VOUT PX PY FRONT HELPER DX DY PCX PCY".split()
Mem = namedtuple("Mem", "s a ty ms rm vs")                  # a pointer into memory: space, C++ of the address, the type there, a matrix's stride, row major?, stride of a vector's elements
Ref = namedtuple("Ref", "x ty")                             # a pointer to a C++ variable
Img = namedtuple("Img", "d ty n")                           # an image or sampler: C++ of the descriptor's byte, its type, (set, binding)

BIN = dict(IAdd="a + b", ISub="a - b", IMul="a * b", FAdd="a + b", FSub="a - b", FMul="a * b", FDiv="fdiv(a, b)", UDiv="udiv(a, b)", SDiv="sdiv(a, b)", UMod="umod(a, b)", SRem="srem(a, b)", SMod="smod(a, b)",
           FRem="frem(a, b)", FMod="fmod(a, b)", LogicalEqual="a == b", LogicalNotEqual="a != b", LogicalOr="a | b", LogicalAnd="a & b", IEqual="a == b", INotEqual="a != b",
           UGreaterThan="a > b", UGreaterThanEqual="a >= b", ULessThan="a < b", ULessThanEqual="a <= b", SGreaterThan="(int)a > (int)b", SGreaterThanEqual="(int)a >= (int)b", SLessThan="(int)a < (int)b",
           SLessThanEqual="(int)a <= (int)b", FOrdEqual="a == b", FUnordNotEqual="a != b", FOrdNotEqual="(a < b) | (a > b)", FUnordEqual="!((a < b) | (a > b))", FOrdLessThan="a < b", FOrdGreaterThan="a > b",
           FOrdLessThanEqual="a <= b", FOrdGreaterThanEqual="a >= b", FUnordLessThan="!(a >= b)", FUnordGreaterThan="!(a <= b)", FUnordLessThanEqual="!(a > b)", FUnordGreaterThanEqual="!(a < b)",
           ShiftRightLogical="a >> (b & 31)", ShiftRightArithmetic="(uint)((int)a >> (b & 31))", ShiftLeftLogical="a << (b & 31)", BitwiseOr="a | b", BitwiseXor="a ^ b", BitwiseAnd="a & b")
UN = dict(ConvertFToU="f2u(a)", ConvertFToS="(uint)f2i(a)", ConvertSToF="(float)(int)a", ConvertUToF="(float)a", UConvert="a", SConvert="a", FConvert="a", QuantizeToF16="h2f(f2h(a))", SNegate="0u - a",
          FNegate="-a", LogicalNot="!a", Not="~a", IsNan="a != a", IsInf="(cast<uint>(a) & 0x7fffffff) == 0x7f800000u", BitReverse="bitrev(a)", BitCount="bitcount(a)",
          **{k + s: f + ("f(a)" if s == "Fine" else "(a)") for s in ("", "Fine", "Coarse") for k, f in (("DPdx", "ddx"), ("DPdy", "ddy"), ("Fwidth", "fwidth"))})
G1 = {k: f"{f}(a)" for k, f in dict(RoundEven="roundeven", Round="roundeven", Trunc="trunc", FAbs="fabs", FSign="fsign", Floor="floor", Ceil="ceil", Fract="fract", Sin="sin", Cos="cos", Tan="tan", Asin="asin", Acos="acos",
      Atan="atan", Sinh="sinh", Cosh="cosh", Tanh="tanh", Asinh="asinh", Acosh="acosh", Atanh="atanh", Exp="exp", Log="log", Exp2="exp2", Log2="log2", Sqrt="sqrt", InverseSqrt="invsqrt", SAbs="uabs",
      FindILsb="findlsb", FindSMsb="findsmsb", FindUMsb="findumsb").items()}
G1.update(SSign="(uint)(((int)a > 0) - ((int)a < 0))", Radians="a * .0174532925f", Degrees="a * 57.2957795f")
G2 = dict(Atan2="atan2(a, b)", Pow="pow(a, b)", FMin="fmin(a, b)", FMax="fmax(a, b)", NMin="fmin(a, b)", NMax="fmax(a, b)", UMin="a < b ? a : b", UMax="a > b ? a : b", SMin="(int)a < (int)b ? a : b",
          SMax="(int)a > (int)b ? a : b", Step="step(a, b)", Ldexp="ldexp2(a, (int)b)")
G3 = dict(FClamp="clamp(a, b, c)", NClamp="clamp(a, b, c)", FMix="mix(a, b, c)", SmoothStep="smoothstep(a, b, c)", Fma="a * b + c", UClamp="(a > b ? a : b) < c ? (a > b ? a : b) : c",
          SClamp="(int)((int)a > (int)b ? a : b) < (int)c ? ((int)a > (int)b ? a : b) : c")
GV = dict(Length="length({0})", Distance="length(fsubv({0}, {1}))", Cross="cross({0}, {1})", Normalize="normalize({0})", FaceForward="faceforward({0}, {1}, {2})", Reflect="reflect({0}, {1})",
          Refract="refract({0}, {1}, {2})", Determinant="det({0})", MatrixInverse="inverse({0})", PackSnorm4x8="packs({0})", PackUnorm4x8="packu({0})", PackSnorm2x16="packs({0})", PackUnorm2x16="packu({0})",
          UnpackSnorm4x8="unpacks<4>({0})", UnpackUnorm4x8="unpacku<4>({0})", UnpackSnorm2x16="unpacks<2>({0})", UnpackUnorm2x16="unpacku<2>({0})",
          PackHalf2x16="(f2h({0}.v[0]) | f2h({0}.v[1]) << 16)", UnpackHalf2x16="{{{{h2f({0} & 0xffff), h2f({0} >> 16)}}}}")
ATOM = dict(AtomicIAdd="add", AtomicAnd="and", AtomicOr="or", AtomicXor="xor", AtomicSMin="smin", AtomicSMax="smax", AtomicUMin="umin", AtomicUMax="umax", AtomicExchange="swap")
FMT = {"r32f": (1, "float"), "rg32f": (2, "float"), "rgb32f": (3, "float"), "rgba32f": (4, "float"), "r32ui": (1, "uint"), "rg32ui": (2, "uint"), "rgb32ui": (3, "uint"), "rgba32ui": (4, "uint"),
       "rgba8": ("unpacku<4>", 4), "rgba8s": ("unpacks<4>", 4), "rg16": ("unpacku<2>", 2), "rg16s": ("unpacks<2>", 2), "rgba8ui": (None, 4), "rg16f": ("half", 2)}
LAMBDA = "__attribute__((always_inline))"


DEST, DRAW = 152, 4096                                      # "blend": bytes of the constant memory; from DRAW on there is no memory, only numbers of the triangle


class Cpp:
    """state: what the pipeline knows, all optional: {"entry": name, "spec": {id: number}, "vertex": {location: {"binding", "stride", "offset", "format", "rate"}},
    "images": {(set, binding): {"filter": "linear" | "nearest", "wrap": "repeat" | "clamp" | "mirror", "format": "rgba8" | "r32f" | "r32ui", "size": (w, h) (optional: a program for images of this size), ...}}, "color": "rgba8" | "rgb565"}
    "blend": True (138K, pixel shaders): the colour is colour * (a0 + a1 * alpha) + what is there * (b0 + b1 * alpha), a0, a1, b0, b1: words DRAW .. of the constants (numbers of the triangle: "draw"); a0 < 0: only what is there;
    what is there: a picture of rgb565, rows of 2048 bytes, whose address is at byte DEST of the constant memory. "draw": [byte or (set, binding), ..]: words of the constant memory (of a descriptor: address
    and size) that are not the same for all triangles of a picture: they become flat numbers of the triangle, in info["varyings"] with "kind": "draw", "component": the byte
    138K: "screen": {"size": (w, h), "perspective": [(location, component), ..]}: a vertex's record starts with what the triangles' program would work out for each corner of each triangle:
    x and y on the screen (12.4, 16 bits each, stopped at +-2048 pixels), z / w, 1 / w (outputs "Screen" 0, 1, 2), and the outputs named are divided by w ("divided"); no gl_Position, no point size
    138K: an image in the raster unit's texture: {"at": (x, y), "size": (w, h), "filter": "nearest", "wrap": "inside", "format": "rgb565" | "d15"}, nearest texels (TEX), or
    {"unit": True, "size": (w, h), "filter": "linear", "wrap": "repeat", "format": "rgb565"}: the whole of it, four texels blended (TEX.L)"""

    def __init__(self, data, state=None):
        self.st = state or {}; self.mod = spirv.read(data) if isinstance(data, (bytes, bytearray)) else data
        self.ty, self.const, self.deco, self.mdeco, self.name, self.vars, self.fn = {}, {}, {}, {}, {}, {}, {}
        self.types, self.out, self.entry, self.mode, self.glsl = [], [], None, {}, set()
        self.info = {"descriptors": {}, "varyings": [], "outputs": [], "shared": 0, "attributes": []}
        self.p = {}                                         # pointers: id -> Mem, Ref or Img
        self.module()

    # ---- module level
    def module(self):
        fn = None; entries = []; modes = []
        for i in self.mod:
            o, a = i.op, i.a
            if fn is not None:
                fn.append(i)
                if o == "FunctionEnd":
                    fn = None
            elif o == "Function":
                fn = self.fn[i.id] = [i]
            elif o == "Name":
                self.name[a[0]] = i.s
            elif o == "Decorate":
                self.deco.setdefault(a[0], {})[a[1]] = a[2:]
            elif o == "MemberDecorate":
                self.mdeco.setdefault((a[0], a[1]), {})[a[2]] = a[3:]
            elif o == "Capability" and a[0] not in (0, 1, 32, 33, 43, 49, 50, 51, 5379):
                raise Err(f"capability {spirv.NAME['CAP'].get(a[0], a[0])} is not supported")
            elif o == "MemoryModel" and a[0] != 0:
                raise Err("only logical addressing")
            elif o == "EntryPoint":
                entries.append((a[0], a[1], i.s, a[2:]))
            elif o in ("ExecutionMode", "ExecutionModeId"):
                modes.append((o, a))
            elif o == "ExtInstImport":
                if i.s == "GLSL.std.450":
                    self.glsl.add(i.id)
            elif o.startswith("Type"):
                self.type(i)
            elif o.startswith(("Constant", "SpecConstant")) or o == "Undef":
                self.constant(i)
            elif o == "Variable":
                self.vars[i.id] = i
        want = self.st.get("entry"); e = [e for e in entries if want in (None, e[2])]
        if not e:
            raise Err(f"no entry point {want or ''}")
        self.entry = e[0]; self.model = spirv.NAME["EXEC"].get(self.entry[0], self.entry[0])
        if self.model not in ("Vertex", "Fragment", "GLCompute"):
            raise Err(f"a {self.model} shader is not supported")
        for o, a in modes:
            if a[0] == self.entry[1]:
                self.mode[a[1]] = [self.num(x) for x in a[2:]] if o == "ExecutionModeId" else a[2:]
        self.local = tuple(self.mode.get(17) or self.mode.get(38) or (1, 1, 1))
        for k, d in self.deco.items():
            if d.get(D["BuiltIn"]) == [B["WorkgroupSize"]] and k in self.const:
                self.local = tuple(self.num(x) for x in self.const[k][1])

    def type(self, i):
        o, a, t = i.op[4:], i.a, None
        if o == "Int":
            if a[0] != 32:
                raise Err(f"{a[0]}-bit integers")
            t = ("int", a[1])
        elif o == "Float":
            if a[0] != 32:
                raise Err(f"{a[0]}-bit floats")
            t = ("float",)
        elif o == "Array":
            t = ("array", a[0], a[1])
        elif o == "Struct":
            t = ("struct", list(a))
        elif o == "Function":
            t = ("fn", a[0], a[1:])
        else:
            t = (o.lower(), *a)
        self.ty[i.id] = t
        if o == "Struct" and all(self.ty[m][0] not in ("runtimearray", "image", "sampler", "sampledimage") for m in a):
            self.types.append(f"struct S{i.id} {{ {' '.join(f'{self.ct(m)} m{k};' for k, m in enumerate(a))} }};")

    def ct(self, t):
        """the C++ type"""
        k = self.ty[t]
        if k[0] in ("void", "bool", "float"):
            return k[0]
        if k[0] == "int":
            return "uint"
        if k[0] == "vector":
            return f"vec<{self.ct(k[1])}, {k[2]}>"
        if k[0] == "matrix":
            return f"mat<{self.ty[k[1]][2]}, {k[2]}>"
        if k[0] == "array":
            return f"arr<{self.ct(k[1])}, {self.num(k[2])}>"
        if k[0] == "struct":
            return f"S{t}"
        raise Err(f"a value of type {k[0]}")

    def num(self, id):
        """a constant's number"""
        c = self.const.get(id)
        if c is None or c[0] != "n":
            raise Err(f"%{id} has to be a constant")
        return c[1]

    def constant(self, i):
        o, a = i.op, i.a; k = self.ty[i.ty][0]
        if o.startswith("Spec") and o not in ("SpecConstantOp", "SpecConstantComposite"):
            s = self.deco.get(i.id, {}).get(D["SpecId"]); v = self.st.get("spec", {}).get(s[0]) if s else None
            if v is not None:
                a = [struct.unpack("<I", struct.pack("<f", v))[0] if k == "float" else int(v) & 0xFFFFFFFF]
                o = "Constant" if k != "bool" else "ConstantTrue" if v else "ConstantFalse"
            o = o.replace("Spec", "")
        if o == "Constant":
            self.const[i.id] = ("n", a[0], i.ty)
        elif o in ("ConstantTrue", "ConstantFalse"):
            self.const[i.id] = ("n", int(o == "ConstantTrue"), i.ty)
        elif o in ("ConstantNull", "Undef"):
            self.const[i.id] = ("n", 0, i.ty) if k in ("int", "float", "bool") else ("0", None, i.ty)
        elif o in ("ConstantComposite", "SpecConstantComposite"):
            self.const[i.id] = ("c", a, i.ty)
        elif o == "SpecConstantOp":
            n = spirv.BYNUM.get(a[0])
            if k in ("int", "bool") and all(x in self.const and self.const[x][0] == "n" for x in a[1:]) and (n in BIN or n in UN or n == "Select"):
                self.const[i.id] = ("n", self.fold(n, [self.const[x][1] for x in a[1:]]) & 0xFFFFFFFF, i.ty)
            else:
                self.const[i.id] = ("e", spirv.Ins(n, i.ty, i.id, a[1:]), i.ty)      # clang folds it

    @staticmethod
    def fold(n, v):
        s = [x - 2 ** 32 if x >> 31 else x for x in v]; a, b = v[0], v[1] if len(v) > 1 else 0; x, y = s[0], s[1] if len(s) > 1 else 0
        q = lambda x, y: abs(x) // abs(y) * (1 if (x < 0) == (y < 0) else -1) if y else 0
        f = dict(IAdd=lambda: a + b, ISub=lambda: a - b, IMul=lambda: a * b, UDiv=lambda: a // b if b else 0, SDiv=lambda: q(x, y), UMod=lambda: a % b if b else 0, SRem=lambda: x - q(x, y) * y, SMod=lambda: x % y if y else 0,
                 ShiftLeftLogical=lambda: a << (b & 31), ShiftRightLogical=lambda: a >> (b & 31), ShiftRightArithmetic=lambda: x >> (b & 31), BitwiseOr=lambda: a | b, BitwiseAnd=lambda: a & b, BitwiseXor=lambda: a ^ b,
                 Not=lambda: ~a, SNegate=lambda: -a, LogicalNot=lambda: 1 - a, LogicalAnd=lambda: a & b, LogicalOr=lambda: a | b, LogicalEqual=lambda: a == b, LogicalNotEqual=lambda: a != b, IEqual=lambda: a == b,
                 INotEqual=lambda: a != b, UGreaterThan=lambda: a > b, UGreaterThanEqual=lambda: a >= b, ULessThan=lambda: a < b, ULessThanEqual=lambda: a <= b, SGreaterThan=lambda: x > y, SGreaterThanEqual=lambda: x >= y,
                 SLessThan=lambda: x < y, SLessThanEqual=lambda: x <= y, Select=lambda: v[1] if a else v[2], UConvert=lambda: a, SConvert=lambda: a)
        if n not in f:
            raise Err(f"OpSpecConstantOp {n}")
        return int(f[n]())

    # ---- values
    def lit(self, id):
        """a constant as a C++ expression"""
        c = self.const[id]; k = self.ty[c[2]][0]
        if c[0] == "n":
            if k == "float":
                f = struct.unpack("<f", struct.pack("<I", c[1]))[0]
                return f"cast<float>({c[1]:#x}u)" if f != f or abs(f) == float("inf") else f"{f.hex()}f"
            return f"{c[1]}u" if k == "int" else "true" if c[1] else "false"
        if c[0] == "0":
            return f"{self.ct(c[2])}{{}}"
        if c[0] == "c":
            b = ", ".join(self.lit(x) for x in c[1])
            return f"{self.ct(c[2])}{{{b}}}" if k == "struct" else f"{self.ct(c[2])}{{{{{b}}}}}"
        return f"({self.value(c[1])})"

    def v(self, id):
        return self.lit(id) if id in self.const else f"v{id}"

    def tyof(self, id):
        return self.const[id][2] if id in self.const else self.vt[id]

    # ---- memory layout
    def matlay(self, st, m):
        d = self.mdeco.get((st, m), {})
        return (d.get(D["MatrixStride"], [0])[0], D["RowMajor"] in d)

    def size(self, t):
        """bytes of a type without decorations (shared memory), or an array's stride"""
        k = self.ty[t]
        if k[0] in ("int", "float", "bool"):
            return 4
        if k[0] == "vector":
            return 4 * k[2]
        if k[0] == "matrix":
            return self.size(k[1]) * k[2]
        if k[0] == "array":
            return self.stride(t) * self.num(k[2])
        if k[0] == "struct":
            return sum(self.size(m) for m in k[1])
        raise Err(f"the size of a {k[0]}")

    def stride(self, t):
        s = self.deco.get(t, {}).get(D["ArrayStride"])
        return s[0] if s else self.size(self.ty[t][1])

    def member(self, st, m):
        o = self.mdeco.get((st, m), {}).get(D["Offset"])
        return o[0] if o else sum(self.size(x) for x in self.ty[st][1][:m])

    def step(self, p, i):
        """the pointer p's element i (an id)"""
        k = self.ty[p.ty]; n = self.const[i][1] if i in self.const and self.const[i][0] == "n" else None
        if isinstance(p, Img):
            return Img(f"({p.d} + 16u * {self.v(i)})", k[1], p.n)
        if isinstance(p, Ref):
            if k[0] == "struct":
                return Ref(f"{p.x}.m{n}", k[1][n])
            return Ref(f"{p.x}.v[{n if n is not None else self.v(i)}]", k[1])
        at = lambda s: f"{p.a} + {n * s}" if n is not None else f"{p.a} + {self.v(i)} * {s}u"
        if k[0] == "struct":
            ms, rm = self.matlay(p.ty, n)
            return p._replace(a=f"{p.a} + {self.member(p.ty, n)}", ty=k[1][n], ms=ms, rm=rm)
        if k[0] in ("array", "runtimearray"):
            return p._replace(a=at(self.stride(p.ty)), ty=k[1])
        if k[0] == "matrix":
            ms = p.ms or self.size(k[1])
            return p._replace(a=at(4 if p.rm else ms), ty=k[1], vs=ms if p.rm else 4)
        if k[0] == "vector":
            return p._replace(a=at(p.vs or 4), ty=k[1], vs=0)
        raise Err(f"an access into a {k[0]}")

    def elems(self, p):
        """a composite's parts: pointers; None: a scalar"""
        k = self.ty[p.ty]
        if k[0] == "struct":
            r = []
            for n, m in enumerate(k[1]):
                ms, rm = self.matlay(p.ty, n); r.append(p._replace(a=f"{p.a} + {self.member(p.ty, n)}", ty=m, ms=ms, rm=rm))
            return r
        if k[0] in ("array", "matrix", "vector"):
            s = self.stride(p.ty) if k[0] == "array" else (4 if p.rm else p.ms or self.size(k[1])) if k[0] == "matrix" else p.vs or 4
            vs = ((p.ms or self.size(k[1])) if p.rm else 4) if k[0] == "matrix" else 0
            n = self.num(k[2]) if k[0] == "array" else k[2]
            if n > 256:
                raise Err("a copy of more than 256 elements at once")
            return [p._replace(a=f"{p.a} + {j * s}", ty=k[1], vs=vs) for j in range(n)]

    def load(self, p):
        if isinstance(p, Ref):
            return p.x
        e = self.elems(p)
        if e is None:
            b = self.ty[p.ty][0] == "bool"
            return f"space<{p.s}>::ld<{'uint' if b else self.ct(p.ty)}>({p.a})" + (" != 0u" if b else "")
        b = ", ".join(self.load(x) for x in e)
        return f"{self.ct(p.ty)}{{{b}}}" if self.ty[p.ty][0] == "struct" else f"{self.ct(p.ty)}{{{{{b}}}}}"

    def store(self, p, x):
        """-> statements"""
        if isinstance(p, Ref):
            return [f"{p.x} = {x};"]
        if p.s not in (1, 3):
            raise Err("a store into memory that is only read")
        e = self.elems(p)
        if e is None:
            return [f"space<{p.s}>::st<{'uint' if self.ty[p.ty][0] == 'bool' else self.ct(p.ty)}>({p.a}, {x});"]
        s = self.ty[p.ty][0] == "struct"
        return [l for n, q in enumerate(e) for l in self.store(q, f"{x}.m{n}" if s else f"{x}.v[{n}]")]

    # ---- module variables
    def globals(self):
        """members of G (private, inputs, outputs), and what fills them"""
        mem, init, fini, shared = [], [], [], 0
        used = {a for f in self.fn.values() for i in f for a in i.a} | set(self.entry[3])
        for id, i in self.vars.items():
            c = i.a[0]; t = self.ty[i.ty][2]; d = self.deco.get(id, {})
            if id not in used:
                continue
            if c in (SC["Uniform"], SC["StorageBuffer"], SC["UniformConstant"]):
                key = (d.get(D["DescriptorSet"], [0])[0], d.get(D["Binding"], [0])[0]); n = 1; b = t
                while self.ty[b][0] == "array":
                    n *= self.num(self.ty[b][2]); b = self.ty[b][1]
                if self.ty[b][0] == "runtimearray":
                    raise Err("an array of descriptors without a size")
                self.info["descriptors"][key] = n; ssbo = c == SC["StorageBuffer"] or D["BufferBlock"] in self.deco.get(b, {})
                self.p[id] = ("desc", key, t, 0 if c == SC["UniformConstant"] else 1 if ssbo else 2)
            elif c == SC["PushConstant"]:
                self.p[id] = Mem(4, f"{PUSH}u", t, 0, False, 0)
            elif c == SC["Workgroup"]:
                self.p[id] = Mem(3, f"(space<3>::p){shared}u", t, 0, False, 0); shared += self.size(t)
            elif c in (SC["Private"], SC["Input"], SC["Output"]):
                self.p[id] = Ref(f"g.g{id}", t); mem.append((self.ct(t), f"g{id}"))
                if len(i.a) > 1:
                    init.append(f"g.g{id} = {self.lit(i.a[1])};")
                if c == SC["Input"]:
                    self.input(id, t, d, init)
                elif c == SC["Output"]:
                    self.output(id, t, d, fini)
            else:
                raise Err(f"a variable of class {spirv.NAME['CLASS'].get(c, c)}")
        self.info["shared"] = shared
        at = DESC
        for k in sorted(self.info["descriptors"]):
            n = self.info["descriptors"][k]; self.info["descriptors"][k] = at; at += 16 * n
        if at > DESC + 16 * DESCS:
            raise Err(f"more than {DESCS} descriptors")
        for id, p in list(self.p.items()):
            if p[0] == "desc" and not isinstance(p, (Mem, Ref, Img)):
                self.p[id] = Img(f"{self.info['descriptors'][p[1]]}u", p[2], p[1] + (p[3],))
        return mem, init, fini

    def leaves(self, x, t, d, loc=None, builtin=None):
        """an interface variable's scalars: (C++, scalar type, location, component, decorations, built-in, index in it)"""
        k = self.ty[t]; loc = d[D["Location"]][0] if D["Location"] in d else loc; builtin = d[D["BuiltIn"]][0] if D["BuiltIn"] in d else builtin; comp = d.get(D["Component"], [0])[0]
        if k[0] == "struct":
            r = []; l = loc
            for m, mt in enumerate(k[1]):
                e = {**{a: b for a, b in d.items() if a not in (D["Location"], D["BuiltIn"], D["Component"])}, **self.mdeco.get((t, m), {})}
                q = self.leaves(f"{x}.m{m}", mt, e, l, None); r += q
                l = max((y[2] for y in q if y[2] is not None), default=-1) + 1 if any(y[2] is not None for y in q) else l
            return r
        if k[0] in ("array", "matrix"):
            r = []; n = self.num(k[2]) if k[0] == "array" else k[2]; e = {a: b for a, b in d.items() if a not in (D["Location"], D["BuiltIn"])}; l = loc
            for j in range(n):
                q = self.leaves(f"{x}.v[{j}]", k[1], e, l, builtin); r += [(*y[:6], y[6] + j if builtin is not None else 0) for y in q]
                l = None if l is None else max(y[2] for y in q) + 1
            return r
        n = k[2] if k[0] == "vector" else 1; s = k[1] if k[0] == "vector" else t
        return [(f"{x}.v[{j}]" if k[0] == "vector" else x, s, loc, comp + j, d, builtin, j) for j in range(n)]

    def input(self, id, t, d, init):
        fr = self.model == "Fragment"
        for x, s, loc, comp, e, bi, j in self.leaves(f"g.g{id}", t, d):
            f = self.ty[s][0] == "float"
            if bi is not None:
                q = {("GLCompute", "NumWorkgroups"): f"__tg_c({NWG + 4 * j}u)", ("GLCompute", "WorkgroupId"): f"__tg_sr({j})", ("GLCompute", "LocalInvocationIndex"): "__tg_sr(SR_LIDX)", ("GLCompute", "WorkgroupSize"): f"{self.local[j % 3]}u",
                     ("GLCompute", "LocalInvocationId"): self.lid(j), ("GLCompute", "GlobalInvocationId"): f"__tg_sr({j}) * {self.local[j % 3]}u + {self.lid(j)}", ("Vertex", "VertexIndex"): "__tg_sr(SR_VERTEX)",
                     ("Vertex", "InstanceIndex"): "__tg_sr(SR_INSTANCE)", ("Vertex", "BaseVertex"): f"__tg_c({BASEV}u)", ("Vertex", "BaseInstance"): f"__tg_c({BASEI}u)", ("Fragment", "FrontFacing"): "__tg_sr(SR_FRONT) != 0u",
                     ("Fragment", "HelperInvocation"): "__tg_sr(SR_HELPER) != 0u", ("Fragment", "PointCoord"): f"__tg_srf(SR_PCX + {j})",
                     ("Fragment", "FragCoord"): ("(float)__tg_sr(SR_PX) + .5f", "(float)__tg_sr(SR_PY) + .5f", "plane(0)", "plane(3)")[j % 4]}.get((self.model, spirv.NAME["BUILTIN"].get(bi, bi)))
                if q is None:
                    raise Err(f"built-in input {spirv.NAME['BUILTIN'].get(bi, bi)}")
                init.append(f"{x} = {q};")
            elif fr:                                        # tri: 0 .. 2 depth, 3 .. 5 1 / w, then three numbers an input (one if it is flat)
                flat = D["Flat"] in e or not f; lin = D["NoPerspective"] in e
                taken = {k for v in self.info["varyings"] for k in range(v["tri"], v["tri"] + (1 if v["kind"] == "flat" else 3))}; at = max(taken, default=5) + 1
                if flat and 15 not in taken and at > 15:
                    at = 15
                at += at == 15 and not flat                 # (a plane does not start at 15: FMAC takes two numbers that are neighbours in C, and 16 is not 15's)
                self.info["varyings"].append({"location": loc, "component": comp, "kind": "flat" if flat else "linear" if lin else "perspective", "tri": at})
                init.append(f"{x} = " + (f"__tg_t{'f' if f else ''}({at})" if flat else f"plane({at})" + ("" if lin else " * w")) + ";")
            elif self.model == "Vertex":
                a = self.st.get("vertex", {}).get(loc, {"binding": 0, "stride": 0, "offset": 16 * loc, "format": "rgba32f" if f else "rgba32ui"}); n, y = FMT[a["format"]]; k = f"a{loc}"
                if not any(z["location"] == loc for z in self.info["attributes"]):
                    self.info["attributes"].append({"location": loc, **a})
                    stride = a["stride"] or 16 * (1 + max([z for z in self.st.get("vertex", {})] or [self.maxloc()]))
                    i = "SR_INSTANCE" if a.get("rate") == "instance" else "SR_VERTEX"
                    init.append(f"uint {k} = __tg_c({VBUF + 4 * a['binding']}u) + __tg_sr({i}) * {stride}u + {a['offset']}u;")
                    if isinstance(n, str) and n != "half":
                        init.append(f"auto {k}v = {n}(__tg_u({k}));")
                    elif n == "half":
                        init.append(f"uint {k}h = __tg_u({k}); vec<float, 2> {k}v = {{{{h2f({k}h & 0xffff), h2f({k}h >> 16)}}}};")
                m = n if isinstance(n, int) else y
                q = (("1.f" if f else "1u") if comp == 3 else "0") if comp >= m else f"__tg_u{'f' if y == 'float' else ''}({k} + {4 * comp})" if isinstance(n, int) else f"(__tg_u({k}) >> {8 * comp} & 255)" if n is None else f"{k}v.v[{comp}]"
                if comp < m and f != (y == "float" if isinstance(n, int) else n is not None):
                    raise Err(f"location {loc}: format {a['format']} for {'a float' if f else 'an integer'}")
                init.append(f"{x} = {q};")
            else:
                raise Err("an input with a location in a compute shader")

    def maxloc(self):
        return max((d[D["Location"]][0] for k, d in self.deco.items() if D["Location"] in d and k in self.vars and self.vars[k].a[0] == SC["Input"]), default=0)

    def lid(self, j):
        x, y, z = self.local; l = "__tg_sr(SR_LIDX)"
        return "0u" if self.local[j % 3] == 1 else (f"umod({l}, {x}u)" if y * z > 1 else l, f"umod(udiv({l}, {x}u), {y}u)" if z > 1 else f"udiv({l}, {x}u)", f"udiv({l}, {x * y}u)")[j % 3]

    def output(self, id, t, d, fini):
        L = self.leaves(f"g.g{id}", t, d)
        if self.model == "Vertex":                          # the vertex's record: position, then the outputs by location and component
            for x, s, loc, comp, e, bi, j in L:
                n = spirv.NAME["BUILTIN"].get(bi, bi) if bi is not None else None
                if n in ("ClipDistance", "CullDistance"):
                    continue                                # (declared in gl_PerVertex by every shader; the raster unit does not use them)
                self.info["outputs"].append({"x": x, "float": self.ty[s][0] == "float", "location": loc, "component": comp, "builtin": n, "key": (0, j) if n == "Position" else (1, 0) if n == "PointSize" else (2 + loc, comp)})
        elif self.model == "Fragment":
            for x, s, loc, comp, e, bi, j in L:
                if bi == B["FragDepth"]:
                    self.info["depth"] = x
                elif bi is None and loc == 0:
                    if self.ty[s][0] != "float":
                        raise Err("a colour output of integers")
                    self.info.setdefault("color", {})[comp] = x
                else:
                    raise Err("one colour attachment only (location 0)" if bi is None else f"built-in output {bi}")
        else:
            raise Err("outputs of a compute shader")

    def finish(self):
        """the end of the shader: what leaves it"""
        r = []
        if self.model == "Vertex":
            o = sorted(self.info["outputs"], key=lambda o: o["key"]); s = self.st.get("screen")
            if "reads" in self.st:                          # (the locations and components the pixel shader reads: the others are not written)
                k = {tuple(x) for x in self.st["reads"]}; o = [q for q in o if q["builtin"] is not None and q["builtin"] != "PointSize" or (q["location"], q["component"]) in k]
            if s and "TG_138K" not in self.st:
                raise Err("screen: 138K only")
            if s:                                           # what the triangles' program would do for every corner, once a vertex: the place on the screen, 1 / w, what is divided by w
                p = {q["component"]: q["x"] for q in o if q["builtin"] == "Position"}; div = {tuple(k) for k in s["perspective"]}; more = dict(s.get("scaled", ())); w, h = s["size"]; one = {"float": True, "location": None}
                r.append(f"float rw = rcp({p[3]}); uint sx = __tg_sat({p[0]} * rw, {8 * w}.f, {8 * w}.5f), sy = __tg_sat({p[1]} * rw, {8 * h}.f, {8 * h}.5f);")
                def by(x, k, r):                            # (what the pixel shader wants x / w or the depth times and plus, too: once a vertex, not for every corner)
                    m, t = (struct.unpack("<f", struct.pack("<I", b & 0xFFFFFFFF))[0] for b in more[k][:2]) if k in more else (1, 0); n = lambda v: f"({v!r}f)"; e = x if m == 1 else f"({x}) * {n(m)}"
                    return {"x": f"({e if not t else e + ' + ' + n(t)}) * rw" if r else f"({x}) * rw" if k not in more else f"({x}) * rw * {n(m)} + {n(t)}", **({"scaled": more[k]} if k in more else {})}
                clip = {tuple(k): a for k, a in dict(s.get("clip", ())).items()}; cw = lambda a: f"__tg_cf({a}u)"
                def rest(q):
                    """an output that is not divided by w: from the place on the screen, by four numbers of the constant memory; or times and plus, if the pixel shader wants that"""
                    k = (q["location"], q["component"]); a = clip.get(k); sc = {"scaled": more[k]} if k in more else {}
                    if a is not None:
                        return {**q, "x": f"{p[0]} * {cw(a)} + {cw(a + 12)} + {p[1]} * {cw(a + 4)} + {p[3]} * {cw(a + 8)}", **sc}
                    m, t = (struct.unpack("<f", struct.pack("<I", b & 0xFFFFFFFF))[0] for b in more[k][:2]) if k in more and q["float"] else (1, 0); return {**q, "x": f"({q['x']}) * {m!r}f" + (f" + {t!r}f" if t else ""), **sc} if m != 1 or t else q
                o += [{"key": k, "location": k[0], "component": k[1], "builtin": None, "float": True, "x": "0.f"} for k in clip if k not in {(q["location"], q["component"]) for q in o}]      # (the shader need not have it)
                o = [{**one, "x": "(sx | sy << 16)", "float": False, "component": 0, "builtin": "Screen"}, *([{**one, **by(p[2], "z", False), "component": 1, "builtin": "Screen"}] if not s.get("depth") else []), {**one, "x": "rw", "component": 2, "builtin": "Screen"},
                     *({**q, **by(q["x"], (q["location"], q["component"]), True), "divided": True} if (q["location"], q["component"]) in div and q["float"] else rest(q) for q in o if q["builtin"] is None)]
            for n, q in enumerate(o):
                q["word"] = n; x = q.pop("x"); f = q.pop("float"); q.pop("key", None)
                r.append(f"space<1>::st<{'float' if f else 'uint'}>((space<1>::p)__tg_sr(SR_VOUT) + {4 * n}, {x});")
            self.info["outputs"] = o; self.info["record"] = 4 * len(o); k = self.st.get("record")
            if k:                                           # (records further apart; a word that is written last: the memory it is made in sees by it that the record is finished)
                j, x = k.get("done", (len(o), 0)); r.append(f"space<1>::st<uint>((space<1>::p)__tg_sr(SR_VOUT) + {4 * j}, {x}u);" if "done" in k else ""); self.info["record"] = k["stride"]
                if len(o) > j or k["stride"] < 4 * (j + 1) or k["stride"] % 4:
                    raise Err(f"a vertex's record of {len(o)} words in {k}")
            k = self.st.get("release")
            if k:                                           # (binding, byte, value): a word in the vertex's input that is written last: the memory it lies in may take the next vertex there
                j = next(a["stride"] for a in self.st["vertex"].values() if a["binding"] == k[0]); r.append(f"space<1>::st<uint>((space<1>::p)(__tg_c({VBUF + 4 * k[0]}u) + __tg_sr(SR_VERTEX) * {j}u + {k[1]}u), {k[2]}u);")
        elif self.model == "Fragment":
            c = self.info.pop("color", {}); x = [c.get(j, "1.f" if j == 3 else "0.f") for j in range(4)]; z = self.info.pop("depth", None)
            self.info["late_z"] = z is not None
            if self.st.get("blend") and any(i.op in ("Kill", "TerminateInvocation", "DemoteToHelperInvocation") for i in self.mod):
                raise Err("blend and discard: the triangles that only keep the picture would be discarded too")
            if self.st.get("blend"):                        # (driver/: the picture so far is in memory; "blend" in Cpp's description)
                r += [f"float al_ = {x[3]}, A_ = __tg_cf({DRAW + 4}u) * al_ + __tg_cf({DRAW}u), B_ = __tg_cf({DRAW + 12}u) * al_ + __tg_cf({DRAW + 8}u); auto o_ = texel<RGB565>::of(there());"]
                x = [f"({x[j]}) * A_ + o_.v[{j}] * B_" for j in range(3)] + [x[3]]
            q = "0u" if not c else f"rgb565({x[0]}, {x[1]}, {x[2]})" if self.st.get("color") == "rgb565" else " | ".join(f"unorm({x[j]}, 255.f) << {8 * j}" for j in range(4))
            r.append(f"q_ = {q}; z_ = {z or 'plane(0)'};" if self.st.get("blend") else f"__tg_emit({q}, {z or 'plane(0)'});")
        return r

    # ---- functions
    def text(self):
        mem, init, fini = self.globals(); z = [(self.info["descriptors"][k], x["size"]) for k, x in self.st.get("images", {}).items() if "size" in x and k in self.info["descriptors"]]; o = [*(["#define TG_SIZES " + " ".join(f"if (d == {a}u) return {{{w}, {h}}};" for a, (w, h) in z)] if z else []), '#include "rt.h"', *self.types, "struct G { " + " ".join(f"{a}& {b};" for a, b in mem) + " };"]      # (variables of their own, so that an index into one leaves the others in registers)
        self.vt = {}; order, seen = [], set()
        def visit(f):
            if f in seen:
                return
            seen.add(f)
            for i in self.fn[f]:
                if i.op == "FunctionCall":
                    visit(i.a[0])
            order.append(f)
        visit(self.entry[1])
        for f in order:
            o += self.function(f)
        o.append('extern "C" void sh_main() {'); o.append("    " + " ".join(f"{a} {b};" for a, b in mem) + f" G g{{{', '.join(b for _, b in mem)}}};")
        if self.model == "Fragment":
            o.append("    float dx = __tg_srf(SR_DX), dy = __tg_srf(SR_DY); auto plane = [=](int k) " + LAMBDA + " { return __tg_tf(k + 2) * dy + (__tg_tf(k + 1) * dx + __tg_tf(k)); };")
        fini = self.finish
        if self.model == "Fragment" and self.st.get("blend"):      # (a0 < 0: only what is there, by a short way: the driver begins a picture that goes on so)
            o.append(f"    auto there = [=]() {LAMBDA} {{ uint x = __tg_sr(SR_PX); return space<1>::ld<uint>((space<1>::p)(__tg_c({DEST}u) + __tg_sr(SR_PY) * 2048u + (x & ~1u) * 2u)) >> ((x & 1u) << 4) & 0xffffu; }};")
            o.append(f"    uint q_; float z_; if (__tg_cf({DRAW}u) < 0.f) {{ q_ = there(); z_ = plane(0); }} else {{"); fini = lambda: self.finish() + ["}", "__tg_emit(q_, z_);"]
        if self.model == "Fragment" and any(v["kind"] == "perspective" for v in self.info["varyings"]):
            o.append("    float w = rcp(plane(3));")
        o += ["    " + x for x in init] + [f"    f{self.entry[1]}(g);"] + ["    " + x for x in fini()] + ["}"]
        return "\n".join(o) + "\n"

    def function(self, f):
        L = self.fn[f]; head = L[0]; par = []; blocks = []; self.phi = {}; decl = {}
        for i in L[1:]:
            if i.op == "FunctionParameter":
                t = self.ty[i.ty]
                if t[0] == "pointer" and t[1] in (SC["Function"], SC["Private"]):
                    self.p[i.id] = Ref(f"v{i.id}", t[2]); par.append(f"{self.ct(t[2])}& v{i.id}")
                elif t[0] == "pointer" and t[1] == SC["UniformConstant"] or t[0] in ("image", "sampler", "sampledimage"):
                    raise Err("an image as a function's argument: build the shader with inlining (spirv-opt --inline-entry-points-exhaustive)")
                elif t[0] == "pointer":
                    raise Err("a pointer into a buffer as a function's argument")
                else:
                    self.vt[i.id] = i.ty; par.append(f"{self.ct(i.ty)} v{i.id}")
            elif i.op == "Label":
                blocks.append((i.id, []))
            elif i.op != "FunctionEnd":
                blocks[-1][1].append(i)
        for b, l in blocks:
            for i in l:
                if i.op == "Variable":
                    t = self.ty[i.ty][2]; self.p[i.id] = Ref(f"v{i.id}", t); decl.setdefault(self.ct(t), []).append(f"v{i.id}")
                elif i.id and self.ty.get(i.ty, ("",))[0] not in ("void", "pointer", "image", "sampler", "sampledimage"):
                    self.vt[i.id] = i.ty; decl.setdefault(self.ct(i.ty), []).append(f"v{i.id}")
                if i.op == "Phi":
                    decl[self.ct(i.ty)].append(f"p{i.id}")
                    for v, p in zip(i.a[::2], i.a[1::2]):
                        self.phi.setdefault(p, []).append((i.id, v))
        self.out = []; self.mems = decl; self.k = 0; labels = {a for _, l in blocks for i in l if i.op in ("Branch", "BranchConditional", "Switch") for a in (i.a[:1] if i.op == "Branch" else i.a[1:3] if i.op == "BranchConditional" else [i.a[1]] + i.a[3::2])}
        at = dict(blocks); self.alone = {b: len(l) == 1 for b, l in blocks}; self.on = {}                     # `if (..) discard;` in a shader with derivatives: the pixel goes on for its neighbours, to where the if ends
        if self.st.get("demote") and any(i.op.startswith(("DPd", "Fwidth")) for i in self.mod):
            for _, l in blocks:
                if len(l) > 1 and l[-2].op == "SelectionMerge" and l[-1].op == "BranchConditional" and at[l[-2].a[0]][0].op != "Unreachable":
                    self.on.update({x: l[-2].a[0] for x in l[-1].a[1:3] if at[x][-1].op in ("Kill", "TerminateInvocation")}); labels |= {l[-2].a[0]}
        for b, l in blocks:
            self.here = b
            if b in labels:
                self.out.append(f"L{b}:;")
            for i in l:
                if i.op in ("Branch", "BranchConditional", "Switch"):
                    self.out += [f"p{d} = {self.v(v)};" for d, v in self.phi.get(b, ())]
                self.ins(i)
        d = [f"    {t} {', '.join(n)};" for t, n in decl.items() if n]
        nm = self.name.get(f, "")
        return [f"INL {self.ct(head.ty)} f{f}({', '.join(['G& g'] + par)}) {{" + (f"  // {nm}" if nm else ""), *d, *("    " + x for x in self.out), "}"]

    def ptr(self, id):
        if id not in self.p:
            raise Err(f"%{id}: a pointer that is not an access into a variable (variable pointers)")
        p = self.p[id]
        if isinstance(p, Img) and p.n[2]:                   # a buffer: its descriptor's address
            return Mem(p.n[2], f"(space<{p.n[2]}>::p)__tg_c({p.d})", p.ty, 0, False, 0)
        return p

    def ins(self, i):
        o, a, P = i.op, i.a, self.out.append
        if o in ("Nop", "Line", "NoLine", "SelectionMerge", "LoopMerge"):
            return
        if o == "Variable":
            if len(i.a) > 1:
                P(f"v{i.id} = {self.lit(i.a[1])};")
        elif o in ("AccessChain", "InBoundsAccessChain"):
            p = self.p.get(a[0]) or self.ptr(a[0])
            for x in a[1:]:
                if isinstance(p, Img) and p.n[2] and self.ty[p.ty][0] == "struct":
                    p = Mem(p.n[2], f"(space<{p.n[2]}>::p)__tg_c({p.d})", p.ty, 0, False, 0)
                p = self.step(p, x)
            if isinstance(p, Mem):
                P(f"a{i.id} = {p.a};"); self.mems.setdefault(f"space<{p.s}>::p", []).append(f"a{i.id}"); p = p._replace(a=f"a{i.id}")
            self.p[i.id] = p
        elif o == "CopyObject" and i.ty in self.ty and self.ty[i.ty][0] == "pointer":
            self.p[i.id] = self.p[a[0]]
        elif o == "Load":
            p = self.p.get(a[0]) or self.ptr(a[0])
            if isinstance(p, Img) and not p.n[2]:
                self.p[i.id] = p
            else:
                P(f"v{i.id} = {self.load(self.ptr(a[0]))};")
        elif o == "Store":
            for l in self.store(self.ptr(a[0]), self.tmp(a[1])):
                P(l)
        elif o == "CopyMemory":
            q = self.ptr(a[1]); self.k += 1
            self.mems.setdefault(self.ct(q.ty), []).append(f"t{self.k}"); P(f"t{self.k} = {self.load(q)};")
            for l in self.store(self.ptr(a[0]), f"t{self.k}"):
                P(l)
        elif o == "ArrayLength":
            p = self.p[a[0]]; m = a[1]
            P(f"v{i.id} = udiv(__tg_c({p.d} + 4u) - {self.member(p.ty, m)}u, {self.stride(self.ty[p.ty][1][m])}u);")
        elif o == "SampledImage":
            p, s = self.p[a[0]], self.p[a[1]]; self.p[i.id] = Img(p.d, i.ty, p.n[:2] + (0, s.n[:2]))
        elif o == "Image":
            self.p[i.id] = self.p[a[0]]
        elif o == "Phi":
            P(f"v{i.id} = p{i.id};")
        elif o == "Branch":
            P(f"goto L{a[0]};")
        elif o == "BranchConditional":
            k = next((k for k in (1, 2) if a[k] in self.on and self.alone[a[k]]), None)
            P(f"if ({self.v(a[0])}) goto L{a[1]}; else goto L{a[2]};" if k is None else f"__tg_killif({'!' * (k == 2)}({self.v(a[0])})); goto L{a[3 - k]};")
        elif o == "Switch":
            P(f"switch ({self.v(a[0])}) {{ " + " ".join(f"case {n}u: goto L{l};" for n, l in zip(a[2::2], a[3::2])) + f" default: goto L{a[1]}; }}")
        elif o in ("Kill", "TerminateInvocation"):
            P("__tg_kill(); " + (f"goto L{self.on[self.here]};" if self.here in self.on else "__builtin_unreachable();"))
        elif o == "DemoteToHelperInvocation":
            P("__tg_kill();")
        elif o == "Unreachable":
            P("__builtin_unreachable();")
        elif o == "Return":
            P("return;")
        elif o == "ReturnValue":
            P(f"return {self.v(a[0])};")
        elif o == "ControlBarrier":
            P("__tg_barrier();")
        elif o == "MemoryBarrier":
            P('__asm__ volatile("" ::: "memory");')
        elif o == "ImageWrite":
            p = self.p[a[0]]; f = self.ty[self.ty[p.ty][1]][0]; fm = self.ty[p.ty][7]
            v = {4: f"packu({self.v(a[2])})", 3: f"cast<uint>(get({self.v(a[2])}, 0))", 24: f"get({self.v(a[2])}, 0)", 33: f"get({self.v(a[2])}, 0)"}.get(fm)
            if v is None:
                raise Err(f"a storage image of format {spirv.NAME['FORMAT'].get(fm, fm)}")
            P(f"space<1>::st<uint>({self.pixel(p, a[1])}, {v});")
        elif o == "AtomicStore":
            p = self.mem(a[0]); P(f"a_swap<{p.s}>({p.a}, {self.v(a[3])});")
        elif o == "FunctionCall":
            x = []
            for y, t in zip(a[1:], self.ty[self.ty_of_fn(a[0])][2]):
                if self.ty[t][0] == "pointer":
                    p = self.ptr(y)
                    if not isinstance(p, Ref):
                        raise Err("a pointer into a buffer as a function's argument")
                    x.append(p.x)
                else:
                    x.append(self.v(y))
            c = f"f{a[0]}({', '.join(['g'] + x)});"
            P(c if self.ty[i.ty][0] == "void" else f"v{i.id} = {c}")
        else:
            P(f"v{i.id} = {self.value(i)};")

    def tmp(self, id):
        return self.v(id) if id not in self.const or self.const[id][0] == "n" else f"({self.v(id)})"

    def ty_of_fn(self, f):
        return self.fn[f][0].a[1]

    def mem(self, id):
        p = self.ptr(id)
        if not isinstance(p, Mem) or p.s not in (1, 3):
            raise Err("an atomic operation outside a storage buffer or shared memory")
        return p

    def pixel(self, p, c):
        """the address of a storage image's texel"""
        c = self.v(c)
        return f"(space<1>::p)__tg_c({p.d}) + (get({c}, 1) * (uint)size_of({p.d}).w + get({c}, 0)) * 4u"

    def mapped(self, i, expr, ops):
        """an operation on each element"""
        e = self.ty[i.ty]; r = self.ct(e[1] if e[0] == "vector" else i.ty)
        x = [self.v(q) for q in ops]
        if e[0] != "vector":
            return f"[&](auto {', auto '.join('abc'[: len(x)])}) {LAMBDA} {{ return {expr}; }}({', '.join(x)})"
        return f"map<{r}>([=](auto {', auto '.join('abc'[: len(x)])}) {LAMBDA} {{ return {expr}; }}, {', '.join(x)})"

    def path(self, x, t, ix):
        for n in ix:
            k = self.ty[t]; x += f".m{n}" if k[0] == "struct" else f".v[{n}]"; t = k[1][n] if k[0] == "struct" else k[1]
        return x

    def value(self, i):
        o, a, v = i.op, i.a, self.v; T = lambda: self.ct(i.ty)
        if o in BIN:
            return self.mapped(i, BIN[o], a)
        if o in UN:
            return self.mapped(i, UN[o], a)
        if o == "Bitcast":
            return self.mapped(i, f"cast<{'float' if (self.ty[i.ty] if self.ty[i.ty][0] != 'vector' else self.ty[self.ty[i.ty][1]])[0] == 'float' else 'uint'}>(a)", a)
        if o == "Select":
            if self.ty[i.ty][0] == "vector" and self.ty[self.tyof(a[0])][0] == "vector" or self.ty[i.ty][0] in ("int", "float", "bool"):
                return self.mapped(i, "a ? b : c", a)
            return f"{v(a[0])} ? {v(a[1])} : {v(a[2])}"
        if o in ("CopyObject", "CopyLogical"):
            if o == "CopyLogical" and self.tyof(a[0]) != i.ty and self.ty[i.ty][0] not in ("int", "float", "vector", "matrix"):
                return f"cast<{T()}>({v(a[0])})"
            return v(a[0])
        if o == "Undef":
            return f"{T()}{{}}"
        if o == "CompositeConstruct":
            k = self.ty[i.ty]
            if k[0] == "struct":
                return f"{T()}{{{', '.join(v(x) for x in a)}}}"
            if k[0] == "vector":                            # (parts may be vectors)
                x = []
                for q in a:
                    t = self.ty[self.tyof(q)]; x += [f"{v(q)}.v[{j}]" for j in range(t[2])] if t[0] == "vector" else [v(q)]
                return f"{T()}{{{{{', '.join(x)}}}}}"
            return f"{T()}{{{{{', '.join(v(x) for x in a)}}}}}"
        if o == "CompositeExtract":
            return self.path(f"({v(a[0])})" if a[0] in self.const else v(a[0]), self.tyof(a[0]), a[1:])
        if o == "CompositeInsert":
            return f"[&]() {LAMBDA} {{ auto r = {v(a[1])}; {self.path('r', i.ty, a[2:])} = {v(a[0])}; return r; }}()"
        if o == "VectorExtractDynamic":
            return f"get({v(a[0])}, (int){v(a[1])})"
        if o == "VectorInsertDynamic":
            return f"[&]() {LAMBDA} {{ auto r = {v(a[0])}; r.v[{v(a[2])}] = {v(a[1])}; return r; }}()"
        if o == "VectorShuffle":
            n = self.ty[self.tyof(a[0])][2]
            return f"{T()}{{{{{', '.join(f'({v(a[0])}).v[0]' if c == 0xFFFFFFFF else f'({v(a[0])}).v[{c}]' if c < n else f'({v(a[1])}).v[{c - n}]' for c in a[2:])}}}}}"
        if o in ("VectorTimesScalar", "MatrixTimesScalar", "VectorTimesMatrix", "MatrixTimesVector", "MatrixTimesMatrix", "OuterProduct", "Dot", "Transpose"):
            f = dict(VectorTimesScalar="fscale", MatrixTimesScalar="mulms", VectorTimesMatrix="mulvm", MatrixTimesVector="mulmv", MatrixTimesMatrix="mulmm", OuterProduct="outer", Dot="dot", Transpose="transpose")[o]
            return f"{f}({', '.join(v(x) for x in a)})"
        if o in ("Any", "All"):
            n = self.ty[self.tyof(a[0])][2]; return "(" + (" | " if o == "Any" else " & ").join(f"({v(a[0])}).v[{j}]" for j in range(n)) + ")"
        if o in ("IAddCarry", "ISubBorrow", "UMulExtended", "SMulExtended"):
            f = {"IAddCarry": ("a + b", "a + b < a"), "ISubBorrow": ("a - b", "a < b"), "UMulExtended": ("a * b", "mulhu(a, b)"), "SMulExtended": ("a * b", "mulhs((int)a, (int)b)")}[o]; m = self.ty[i.ty][1]
            return f"{T()}{{{', '.join(self.mapped(spirv.Ins(o, m[k], 0, a), f'(uint)({f[k]})', a) for k in (0, 1))}}}"
        if o in ("BitFieldInsert", "BitFieldSExtract", "BitFieldUExtract"):
            f, k = ("bfi", 2) if o[8] == "I" else ("bfs", 1) if o[8] == "S" else ("bfu", 1)
            return self.mapped(i, f"{f}({'a, b' if k == 2 else 'a'}, {v(a[-2])}, {v(a[-1])})", a[:k])
        if o == "IsHelperInvocationEXT":
            return "__tg_sr(SR_HELPER) != 0u"
        if o in ATOM:
            p = self.mem(a[0]); return f"a_{ATOM[o]}<{p.s}>({p.a}, {v(a[3])})"
        if o in ("AtomicIIncrement", "AtomicIDecrement", "AtomicISub", "AtomicLoad", "AtomicCompareExchange"):
            p = self.mem(a[0])
            if o == "AtomicLoad":
                return f"a_or<{p.s}>({p.a}, 0u)"
            if o == "AtomicCompareExchange":
                return f"a_cas<{p.s}>({p.a}, {v(a[4])}, {v(a[5])})"
            return f"a_add<{p.s}>({p.a}, {'1u' if 'Inc' in o else '~0u' if 'Dec' in o else '0u - ' + v(a[3])})"
        if o.startswith("Image"):
            return self.image(i)
        if o == "ExtInst":
            if a[0] not in self.glsl:
                raise Err("instructions of another set than GLSL.std.450")
            return self.ext(i, spirv.GLSL_NAME.get(a[1], a[1]), a[2:])
        raise Err(f"Op{o} is not supported")

    def ext(self, i, n, a):
        v = self.v
        for t in (G1, G2, G3):
            if n in t:
                return self.mapped(i, t[n], a)
        if n in GV:
            return GV[n].format(*(f"({v(x)})" for x in a))
        if n in ("Modf", "ModfStruct", "Frexp", "FrexpStruct"):
            t = i.ty if n in ("Modf", "Frexp") else self.ty[i.ty][1][0]; w = lambda e, t: self.mapped(spirv.Ins("", t, 0, a[:1]), e, a[:1])
            if n[0] == "M":
                x, y = "a - trunc(a)", "trunc(a)"
            else:                                           # a = x 2^y, x in 0.5 .. 1
                x, y = "a == 0 ? a : cast<float>((cast<uint>(a) & 0x807fffffu) | 0x3f000000u)", "a == 0 ? 0u : (cast<uint>(a) >> 23 & 255) - 126"
            if n.endswith("Struct"):
                return f"{self.ct(i.ty)}{{{w(x, t)}, {w(y, self.ty[i.ty][1][1])}}}"
            p = self.ptr(a[1]); self.k += 1; self.mems.setdefault(self.ct(p.ty), []).append(f"t{self.k}"); self.out.append(f"t{self.k} = {w(y, p.ty)};"); r = w(x, t)
            self.mems.setdefault(self.ct(i.ty), []).append(f"u{self.k}"); self.out.append(f"u{self.k} = {r};"); self.out += self.store(p, f"t{self.k}")
            return f"u{self.k}"
        raise Err(f"GLSL.std.450 {n} is not supported")

    def image(self, i):
        o, a, v = i.op, i.a, self.v; p = self.p[a[0]]; t = self.ty[p.ty]; t = self.ty[t[1]] if t[0] == "sampledimage" else t      # ("image", sampled type, dim, depth, arrayed, ms, sampled, format)
        if t[2] not in (1,) or t[4] or t[5]:
            raise Err(f"an image that is not a plain 2D one (dimension {spirv.NAME['DIM'].get(t[2], t[2])}{', an array' if t[4] else ''}{', multisampled' if t[5] else ''})")
        if o == "ImageQuerySize" or o == "ImageQuerySizeLod":
            return f"{self.ct(i.ty)}{{{{(uint)size_of({p.d}).w, (uint)size_of({p.d}).h}}}}"
        if o == "ImageQueryLevels":
            return "1u"
        s = {**self.st.get("images", {}).get(p.n[:2], {}), **(self.st.get("images", {}).get(p.n[3], {}) if len(p.n) > 3 else {})}; integer = self.ty[t[1]][0] != "float"
        F = s.get("format", "r32ui" if integer else "rgba8").upper(); W = s.get("wrap", "repeat").upper(); linear = s.get("filter", "linear") == "linear" and not integer
        if integer != (F == "R32UI"):
            raise Err(f"image {p.n[:2]}: format {F.lower()} for {'an integer' if integer else 'a float'} sampler")
        n = {"Fetch": 2, "Read": 2, "Gather": 3}.get(o[5:], 3 if "Dref" in o else 2); m = a[n] if len(a) > n else 0; q = list(a[n + 1:]); ox = oy = "0"
        for bit, k in ((1, 1), (2, 1), (4, 2), (8, 1), (16, 1), (32, 1), (64, 1)):      # (one level: the level of detail does not matter)
            if m & bit:
                x = q[:k]; q = q[k:]
                if bit in (8, 16):
                    ox, oy = f"(int){v(x[0])}.v[0]", f"(int){v(x[0])}.v[1]"
                elif bit in (32, 64):
                    raise Err("textureGatherOffsets, sample operands")
        c = v(a[1])
        if "at" in s:                                       # a part of the raster unit's texture: {"at": (x, y), "size": (w, h)}, texels
            if (F, "Dref" in o) not in (("RGB565", False), ("D15", True)) or o not in ("ImageSampleImplicitLod", "ImageSampleExplicitLod", "ImageSampleDrefImplicitLod", "ImageSampleDrefExplicitLod") or linear or W != "INSIDE" or (ox, oy) != ("0", "0"):
                raise Err(f"image {p.n[:2]}: the raster unit's texture gives the nearest texel of rgb565 images and compares d15 ones; wrap: inside")
            if any(k % 128 + n > 128 and n != 256 for k, n in zip(s["at"], s["size"])):
                raise Err(f"image {p.n[:2]}: a place in the raster unit's texture is a number in -128 .. 127: an image lies in one half, or is all of the 256 texels (at 128: coordinates 0 .. 1, at 0: -1/2 .. 1/2)")
            x, y = ((k + 128) % 256 - 128 for k in s["at"]); xy = f"vec<float, 2>{{{{({c}).v[0], ({c}).v[1]}}}}"; q = f"{F}, {256 * x}, {256 * y}, {256 * s['size'][0]}, {256 * s['size'][1]}"
            return f"unitshadow<{q}>({xy}, {v(a[2])})" if "Dref" in o else f"texel<{F}>::of(unit<{q}>({xy}))"
        if o == "ImageRead":
            x = f"space<1>::ld<uint>({self.pixel(p, a[1])})"; f = t[7]
            r = {4: f"unpacku<4>({x})", 3: f"texel<R32F>::of({x})", 24: f"texel<R32UI>::of({x})", 33: f"texel<R32UI>::of({x})"}.get(f)
            if r is None:
                raise Err(f"a storage image of format {spirv.NAME['FORMAT'].get(f, f)}")
            return r if self.ty[i.ty][0] == "vector" else f"({r}).v[0]"
        if o == "ImageFetch":
            return f"fetch<{F}>({p.d}, (int){c}.v[0] + {ox}, (int){c}.v[1] + {oy})"
        if (ox, oy) != ("0", "0") and W == "MIRROR":
            raise Err("an offset with mirrored repeat")
        xy = f"vec<float, 2>{{{{({c}).v[0], ({c}).v[1]}}}}"
        if o == "ImageGather":
            k = self.num(a[2]); return f"[&]() {LAMBDA} {{ bil q = four<{W}>({p.d}, {xy}, {ox}, {oy}); return {self.ct(i.ty)}{{{{" + ", ".join(f"texel<{F}>::of(q.t[{j}]).v[{k}]" for j in (2, 3, 1, 0)) + "}}; }()"
        if "Proj" in o:
            xy = f"[&]() {LAMBDA} {{ float r = rcp(({c}).v[{self.ty[self.tyof(a[1])][2] - 1}]); return vec<float, 2>{{{{({c}).v[0] * r, ({c}).v[1] * r}}}}; }}()"
        if s.get("unit"):                                   # the raster unit's texture: {"unit": True, "size": (w, h), "format": "rgb565", "filter": "linear", "wrap": "repeat"}
            z = s.get("size", (0, 0))
            if F != "RGB565" or W != "REPEAT" or not linear or "Dref" in o or (ox, oy) != ("0", "0") or any(x not in (8, 16, 32, 64, 128, 256) for x in z):
                raise Err(f"image {p.n[:2]}: the raster unit's texture is linear, repeated, rgb565, its sides powers of 2 from 8 to 256")
            return f"unitlinear({xy}, {z[0]}.f, {z[1]}.f)"
        if F == "RGB565":
            raise Err(f"image {p.n[:2]}: rgb565 only in the raster unit's texture")
        if "Dref" in o:
            return f"shadow<{F}, {W}, {int(linear)}>({p.d}, {xy}, {v(a[2])}, {ox}, {oy})"
        return f"{'linear' if linear else 'nearest'}<{F}, {W}>({p.d}, {xy}, {ox}, {oy})"
