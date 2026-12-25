"""SPIR-V: reads the binary (.spv), and assembles the text that spirv-dis writes (.spvasm), for tests without glslang."""
import re
import struct


class Err(Exception):
    pass


# name, number, t: has a type, r: has a result, the operands: i an id, n a number, s a string, * the rest is like that; a name in capitals: one of ENUM
OPS = {}
for l in """Nop 0|Undef 1 tr|Source 3 *|SourceExtension 4 s|Name 5 i s|MemberName 6 i n s|String 7 r s|Line 8 i n n|Extension 10 s|ExtInstImport 11 r s|ExtInst 12 tr i X i*
MemoryModel 14 ADDR MODEL|EntryPoint 15 EXEC i s i*|ExecutionMode 16 i MODE n*|Capability 17 CAP|TypeVoid 19 r|TypeBool 20 r|TypeInt 21 r n n|TypeFloat 22 r n|TypeVector 23 r i n|TypeMatrix 24 r i n
TypeImage 25 r i DIM n n n n FORMAT|TypeSampler 26 r|TypeSampledImage 27 r i|TypeArray 28 r i i|TypeRuntimeArray 29 r i|TypeStruct 30 r i*|TypePointer 32 r CLASS i|TypeFunction 33 r i i*
ConstantTrue 41 tr|ConstantFalse 42 tr|Constant 43 tr V|ConstantComposite 44 tr i*|ConstantNull 46 tr|SpecConstantTrue 48 tr|SpecConstantFalse 49 tr|SpecConstant 50 tr V|SpecConstantComposite 51 tr i*
SpecConstantOp 52 tr OP *|Function 54 tr CONTROL i|FunctionParameter 55 tr|FunctionEnd 56|FunctionCall 57 tr i i*|Variable 59 tr CLASS i*|ImageTexelPointer 60 tr i i i|Load 61 tr i ACCESS n*|Store 62 i i ACCESS n*
CopyMemory 63 i i ACCESS n*|AccessChain 65 tr i i*|InBoundsAccessChain 66 tr i i*|ArrayLength 68 tr i n|Decorate 71 i DECO *|MemberDecorate 72 i n DECO *|DecorationGroup 73 r|GroupDecorate 74 i i*
VectorExtractDynamic 77 tr i i|VectorInsertDynamic 78 tr i i i|VectorShuffle 79 tr i i n*|CompositeConstruct 80 tr i*|CompositeExtract 81 tr i n*|CompositeInsert 82 tr i i n*|CopyObject 83 tr i|Transpose 84 tr i
SampledImage 86 tr i i|ImageSampleImplicitLod 87 tr i i IMAGE i*|ImageSampleExplicitLod 88 tr i i IMAGE i*|ImageSampleDrefImplicitLod 89 tr i i i IMAGE i*|ImageSampleDrefExplicitLod 90 tr i i i IMAGE i*
ImageSampleProjImplicitLod 91 tr i i IMAGE i*|ImageSampleProjExplicitLod 92 tr i i IMAGE i*|ImageSampleProjDrefImplicitLod 93 tr i i i IMAGE i*|ImageSampleProjDrefExplicitLod 94 tr i i i IMAGE i*|ImageFetch 95 tr i i IMAGE i*|ImageGather 96 tr i i i IMAGE i*|ImageDrefGather 97 tr i i i IMAGE i*|ImageRead 98 tr i i IMAGE i*|ImageWrite 99 i i i IMAGE i*|Image 100 tr i|ImageQuerySizeLod 103 tr i i|ImageQuerySize 104 tr i
ImageQueryLod 105 tr i i|ImageQueryLevels 106 tr i|ConvertFToU 109 tr i|ConvertFToS 110 tr i|ConvertSToF 111 tr i|ConvertUToF 112 tr i|UConvert 113 tr i|SConvert 114 tr i|FConvert 115 tr i|QuantizeToF16 116 tr i|Bitcast 124 tr i
SNegate 126 tr i|FNegate 127 tr i|IAdd 128 tr i i|FAdd 129 tr i i|ISub 130 tr i i|FSub 131 tr i i|IMul 132 tr i i|FMul 133 tr i i|UDiv 134 tr i i|SDiv 135 tr i i|FDiv 136 tr i i|UMod 137 tr i i|SRem 138 tr i i
SMod 139 tr i i|FRem 140 tr i i|FMod 141 tr i i|VectorTimesScalar 142 tr i i|MatrixTimesScalar 143 tr i i|VectorTimesMatrix 144 tr i i|MatrixTimesVector 145 tr i i|MatrixTimesMatrix 146 tr i i|OuterProduct 147 tr i i
Dot 148 tr i i|IAddCarry 149 tr i i|ISubBorrow 150 tr i i|UMulExtended 151 tr i i|SMulExtended 152 tr i i|Any 154 tr i|All 155 tr i|IsNan 156 tr i|IsInf 157 tr i|LogicalEqual 164 tr i i|LogicalNotEqual 165 tr i i
LogicalOr 166 tr i i|LogicalAnd 167 tr i i|LogicalNot 168 tr i|Select 169 tr i i i|IEqual 170 tr i i|INotEqual 171 tr i i|UGreaterThan 172 tr i i|SGreaterThan 173 tr i i|UGreaterThanEqual 174 tr i i
SGreaterThanEqual 175 tr i i|ULessThan 176 tr i i|SLessThan 177 tr i i|ULessThanEqual 178 tr i i|SLessThanEqual 179 tr i i|FOrdEqual 180 tr i i|FUnordEqual 181 tr i i|FOrdNotEqual 182 tr i i
FUnordNotEqual 183 tr i i|FOrdLessThan 184 tr i i|FUnordLessThan 185 tr i i|FOrdGreaterThan 186 tr i i|FUnordGreaterThan 187 tr i i|FOrdLessThanEqual 188 tr i i|FUnordLessThanEqual 189 tr i i
FOrdGreaterThanEqual 190 tr i i|FUnordGreaterThanEqual 191 tr i i|ShiftRightLogical 194 tr i i|ShiftRightArithmetic 195 tr i i|ShiftLeftLogical 196 tr i i|BitwiseOr 197 tr i i|BitwiseXor 198 tr i i
BitwiseAnd 199 tr i i|Not 200 tr i|BitFieldInsert 201 tr i i i i|BitFieldSExtract 202 tr i i i|BitFieldUExtract 203 tr i i i|BitReverse 204 tr i|BitCount 205 tr i|DPdx 207 tr i|DPdy 208 tr i|Fwidth 209 tr i
DPdxFine 210 tr i|DPdyFine 211 tr i|FwidthFine 212 tr i|DPdxCoarse 213 tr i|DPdyCoarse 214 tr i|FwidthCoarse 215 tr i|ControlBarrier 224 i i i|MemoryBarrier 225 i i|AtomicLoad 227 tr i i i|AtomicStore 228 i i i i
AtomicExchange 229 tr i i i i|AtomicCompareExchange 230 tr i i i i i i|AtomicIIncrement 232 tr i i i|AtomicIDecrement 233 tr i i i|AtomicIAdd 234 tr i i i i|AtomicISub 235 tr i i i i|AtomicSMin 236 tr i i i i
AtomicUMin 237 tr i i i i|AtomicSMax 238 tr i i i i|AtomicUMax 239 tr i i i i|AtomicAnd 240 tr i i i i|AtomicOr 241 tr i i i i|AtomicXor 242 tr i i i i|Phi 245 tr i*|LoopMerge 246 i i LOOP n*|SelectionMerge 247 i SELECT
Label 248 r|Branch 249 i|BranchConditional 250 i i i n*|Switch 251 i i SW|Kill 252|Return 253|ReturnValue 254 i|Unreachable 255|NoLine 317|ModuleProcessed 330 s|ExecutionModeId 331 i MODE i*|CopyLogical 400 tr i
TerminateInvocation 4416|DemoteToHelperInvocation 5380|IsHelperInvocationEXT 5381 tr""".replace("\n", "|").split("|"):
    w = l.split(); tr = w[2] if len(w) > 2 and w[2] in ("t", "r", "tr") else ""
    OPS[w[0]] = (int(w[1]), "t" in tr, "r" in tr, w[2 + bool(tr):])
BYNUM = {v[0]: k for k, v in OPS.items()}

names = lambda s: {k: int(v, 0) for k, v in (x.split("=") for x in s.split())}
ENUM = {
    "CAP": names("ImageGatherExtended=25 UniformBufferArrayDynamicIndexing=28 SampledImageArrayDynamicIndexing=29 StorageBufferArrayDynamicIndexing=30 StorageImageArrayDynamicIndexing=31 DrawParameters=4427 Matrix=0 Shader=1 Float16=9 Float64=10 Int64=11 Int16=22 StorageImageExtendedFormats=49 ImageQuery=50 DerivativeControl=51 Sampled1D=43 DemoteToHelperInvocation=5379 ClipDistance=32 CullDistance=33"),
    "ADDR": names("Logical=0"), "MODEL": names("Simple=0 GLSL450=1 Vulkan=3"), "EXEC": names("Vertex=0 TessellationControl=1 TessellationEvaluation=2 Geometry=3 Fragment=4 GLCompute=5 Kernel=6"),
    "MODE": names("PixelCenterInteger=6 OriginUpperLeft=7 OriginLowerLeft=8 EarlyFragmentTests=9 DepthReplacing=12 DepthGreater=14 DepthLess=15 DepthUnchanged=16 LocalSize=17 LocalSizeId=38"),
    "DIM": names("1D=0 2D=1 3D=2 Cube=3 Rect=4 Buffer=5 SubpassData=6"), "FORMAT": names("Unknown=0 Rgba32f=1 Rgba16f=2 R32f=3 Rgba8=4 Rgba8Snorm=5 R32i=24 Rgba32ui=30 R32ui=33"),
    "CLASS": names("UniformConstant=0 Input=1 Uniform=2 Output=3 Workgroup=4 CrossWorkgroup=5 Private=6 Function=7 Generic=8 PushConstant=9 AtomicCounter=10 Image=11 StorageBuffer=12"),
    "CONTROL": names("None=0 Inline=1 DontInline=2 Pure=4 Const=8"), "ACCESS": names("None=0 Volatile=1 Aligned=2 Nontemporal=4"), "LOOP": names("None=0 Unroll=1 DontUnroll=2"), "SELECT": names("None=0 Flatten=1 DontFlatten=2"),
    "IMAGE": names("None=0 Bias=1 Lod=2 Grad=4 ConstOffset=8 Offset=0x10 ConstOffsets=0x20 Sample=0x40"),
    "DECO": names("RelaxedPrecision=0 SpecId=1 Block=2 BufferBlock=3 RowMajor=4 ColMajor=5 ArrayStride=6 MatrixStride=7 GLSLShared=8 GLSLPacked=9 BuiltIn=11 NoPerspective=13 Flat=14 Patch=15 Centroid=16 Sample=17 "
                  "Invariant=18 Restrict=19 Aliased=20 Volatile=21 Coherent=23 NonWritable=24 NonReadable=25 Uniform=26 Location=30 Component=31 Index=32 Binding=33 DescriptorSet=34 Offset=35 NoContraction=42 NonUniform=5300"),
    "BUILTIN": names("Position=0 PointSize=1 ClipDistance=3 CullDistance=4 VertexId=5 InstanceId=6 PrimitiveId=7 FragCoord=15 PointCoord=16 FrontFacing=17 SampleId=18 FragDepth=22 HelperInvocation=23 NumWorkgroups=24 "
                     "WorkgroupSize=25 WorkgroupId=26 LocalInvocationId=27 GlobalInvocationId=28 LocalInvocationIndex=29 VertexIndex=42 InstanceIndex=43 BaseVertex=4424 BaseInstance=4425 DrawIndex=4426"),
}
NAME = {k: {n: x for x, n in v.items()} for k, v in ENUM.items()}
GLSL = {n: k + 1 for k, n in enumerate("""Round RoundEven Trunc FAbs SAbs FSign SSign Floor Ceil Fract Radians Degrees Sin Cos Tan Asin Acos Atan Sinh Cosh Tanh Asinh Acosh Atanh Atan2 Pow Exp Log Exp2 Log2 Sqrt InverseSqrt
Determinant MatrixInverse Modf ModfStruct FMin UMin SMin FMax UMax SMax FClamp UClamp SClamp FMix IMix Step SmoothStep Fma Frexp FrexpStruct Ldexp PackSnorm4x8 PackUnorm4x8 PackSnorm2x16 PackUnorm2x16 PackHalf2x16
PackDouble2x32 UnpackSnorm2x16 UnpackUnorm2x16 UnpackHalf2x16 UnpackSnorm4x8 UnpackUnorm4x8 UnpackDouble2x32 Length Distance Cross Normalize FaceForward Reflect Refract FindILsb FindSMsb FindUMsb InterpolateAtCentroid
InterpolateAtSample InterpolateAtOffset NMin NMax NClamp""".split())}
GLSL_NAME = {v: k for k, v in GLSL.items()}


class Ins:
    """op without "Op", ty and id (numbers or None), a: the operands' words; s: the string if it has one"""
    __slots__ = ("op", "ty", "id", "a", "s")

    def __init__(self, op, ty, id, a, s=None):
        self.op, self.ty, self.id, self.a, self.s = op, ty, id, a, s

    def __repr__(self):
        return f"{'%%%d = ' % self.id if self.id else ''}Op{self.op} {self.ty or ''} {self.a} {self.s or ''}"


def _str(w):
    """the words from a string on -> (string, how many words it took)"""
    b = struct.pack(f"<{len(w)}I", *w); n = b.find(b"\0")
    if n < 0:
        raise Err("a string without an end")
    return b[:n].decode("utf-8", "replace"), n // 4 + 1


def read(data):
    """a module's bytes -> its instructions"""
    if len(data) < 20 or len(data) % 4:
        raise Err("not a SPIR-V module")
    e = "<" if data[:4] == b"\x03\x02\x23\x07" else ">"
    w = struct.unpack(f"{e}{len(data) // 4}I", data)
    if w[0] != 0x07230203:
        raise Err("not a SPIR-V module")
    out, p = [], 5
    while p < len(w):
        n, op = w[p] >> 16, w[p] & 0xFFFF
        if n == 0 or p + n > len(w):
            raise Err(f"instruction at word {p}: its length is wrong")
        a = list(w[p + 1: p + n]); p += n
        if op not in BYNUM:
            raise Err(f"SPIR-V instruction {op} is not supported")
        name = BYNUM[op]; _, t, r, k = OPS[name]
        ty = a.pop(0) if t else None; id = a.pop(0) if r else None; s = None
        if "s" in k:
            j = k.index("s"); s, m = _str(a[j:]); a[j: j + m] = []
        out.append(Ins(name, ty, id, a, s))
    return out


# ---- the text
def assemble(text):
    """what spirv-dis writes (with names or numbers for ids) -> the module's bytes"""
    ids, types, out = {}, {}, []
    def id(t):
        if not t.startswith("%"):
            raise Err(f"line {ln}: {t} is not an id")
        return ids.setdefault(t[1:], len(ids) + 1)
    def num(t):
        return int(t, 0) & 0xFFFFFFFF
    def string(t):
        b = t.encode() + b"\0"; b += b"\0" * (-len(b) % 4)
        return list(struct.unpack(f"<{len(b) // 4}I", b))
    def flags(k, t):
        return sum(ENUM[k][x] if x in ENUM[k] else num(x) for x in t.split("|"))
    for ln, l in enumerate(text.split("\n"), 1):
        w = [m[0] for m in re.finditer(r'"(?:[^"\\]|\\.)*"|;.*|\S+', l)]
        w = [x for x in w if not x.startswith(";")]
        if not w:
            continue
        res = None
        if len(w) > 1 and w[1] == "=":
            res = id(w[0]); w = w[2:]
        name = w.pop(0)[2:]
        if name not in OPS:
            raise Err(f"line {ln}: Op{name} is not known")
        n, t, r, k = OPS[name]
        a = []; ty = None
        if t:
            ty = id(w.pop(0)); a.append(ty)
        if r != (res is not None):
            raise Err(f"line {ln}: Op{name} {'has a' if r else 'has no'} result")
        if r:
            a.append(res)
        k = list(k)
        while w:
            if not k:
                raise Err(f"line {ln}: too many operands")
            q = k[0]
            if q[-1] != "*":
                k.pop(0)
            x = w.pop(0); q0 = q if q == "*" else q.rstrip("*")
            if q0 == "i":
                a.append(id(x))
            elif q0 == "s":
                a += string(re.sub(r"\\(.)", r"\1", x[1:-1]))
            elif q0 == "V":                                 # a number of the type before
                f = types[ty]
                a.append(struct.unpack("<I", struct.pack("<f", float.fromhex(x) if "0x" in x else float(x)))[0] if f == "Float" else num(x))
            elif q0 == "X":
                a.append(GLSL[x] if x in GLSL else num(x))
            elif q0 == "OP":
                a.append(OPS[x][0])
            elif q0 == "SW":
                a.append(num(x)); a.append(id(w.pop(0))); k = ["SW"]
            elif q0 in ENUM:
                a.append(flags(q0, x))
            else:                                           # n or *: a number, an id, a string or a built-in's name
                a += string(x[1:-1]) if x[0] == '"' else [id(x) if x[0] == "%" else ENUM["BUILTIN"][x] if x in ENUM["BUILTIN"] else 2 if x == "GLSL" else num(x)]
        if name.startswith("Type"):
            types[res] = name[4:]
        out.append([(len(a) + 1) << 16 | n] + a)
    w = [0x07230203, 0x00010000, 0, len(ids) + 1, 0] + [x for i in out for x in i]
    return struct.pack(f"<{len(w)}I", *w)
