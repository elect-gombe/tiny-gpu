"""Every SPIR-V operation that tocpp.py takes, on its own in a compute shader, against Python: called by test.py."""
import math
import struct

import numpy as np

import k138
import sim32
import spirv
import spv

U, FL = np.uint32, np.float32
s32 = lambda x: x - 2 ** 32 if x >> 31 else x
f_of = lambda b: struct.unpack("<f", struct.pack("<I", b & 0xFFFFFFFF))[0]
def b_of(f):
    try:
        return struct.unpack("<I", struct.pack("<f", f))[0]
    except OverflowError:
        return 0x7F800000 if f > 0 else 0xFF800000
tdiv = lambda a, b: abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
clz = lambda x: 32 - x.bit_length()
HEAD = """OpCapability Shader
%glsl = OpExtInstImport "GLSL.std.450"
OpMemoryModel Logical GLSL450
OpEntryPoint GLCompute %main "main" %id
OpExecutionMode %main LocalSize 1 1 1
OpDecorate %id BuiltIn GlobalInvocationId
OpDecorate %rtu ArrayStride 4
OpDecorate %BU Block
OpMemberDecorate %BU 0 Offset 0
OpDecorate %inp DescriptorSet 0
OpDecorate %inp Binding 0
OpDecorate %outp DescriptorSet 0
OpDecorate %outp Binding 1
%void = OpTypeVoid
%fnt = OpTypeFunction %void
%uint = OpTypeInt 32 0
%int = OpTypeInt 32 1
%float = OpTypeFloat 32
%bool = OpTypeBool
%v2f = OpTypeVector %float 2
%v3f = OpTypeVector %float 3
%v4f = OpTypeVector %float 4
%v2u = OpTypeVector %uint 2
%v3u = OpTypeVector %uint 3
%v4u = OpTypeVector %uint 4
%v2b = OpTypeVector %bool 2
%m2 = OpTypeMatrix %v2f 2
%m3 = OpTypeMatrix %v3f 3
%s2u = OpTypeStruct %uint %uint
%sfi = OpTypeStruct %float %int
%sff = OpTypeStruct %float %float
%pi3 = OpTypePointer Input %v3u
%piu = OpTypePointer Input %uint
%id = OpVariable %pi3 Input
%rtu = OpTypeRuntimeArray %uint
%BU = OpTypeStruct %rtu
%pBU = OpTypePointer StorageBuffer %BU
%psu = OpTypePointer StorageBuffer %uint
%inp = OpVariable %pBU StorageBuffer
%outp = OpVariable %pBU StorageBuffer
%pff = OpTypePointer Function %float
%pfv = OpTypePointer Function %v4f
""" + "".join(f"%u{k} = OpConstant %uint {k}\n%i{k} = OpConstant %int {k}\n" for k in range(33)) + "%i32k = OpConstant %int 32768\n%f0 = OpConstant %float 0.0\n%f1 = OpConstant %float 1.0\n%fh = OpConstant %float 0.5\n%ten = OpConstant %uint 10\n%bigdiv = OpConstant %uint 1000003\n%m7 = OpConstant %int -7\n"
BODY = """%main = OpFunction %void None %fnt
%entry = OpLabel
{vars}
%pidx = OpAccessChain %piu %id %u0
%idx = OpLoad %uint %pidx
%base = OpIMul %uint %idx %u4
""" + "".join(f"%o{k} = OpIAdd %uint %base %u{k}\n%p{k} = OpAccessChain %psu %inp %u0 %o{k}\n%x{k} = OpLoad %uint %p{k}\n%s{k} = OpBitcast %int %x{k}\n%f_{k} = OpBitcast %float %x{k}\n" for k in range(4)) + """%b0 = OpINotEqual %bool %x0 %u0
%b1 = OpUGreaterThan %bool %x1 %x0
{body}
%outi = OpAccessChain %psu %outp %u0 %idx
OpStore %outi {res}
OpReturn
OpFunctionEnd
"""
# (name, result type: u i f b, SPIR-V that makes %r, Python of a, b, c, d (signed for "i"), inputs: "i" any, "s" shift, "f" floats, tolerance: relative and absolute, or 0: exact)
def op2(n, t, f, k="i", tol=0):
    x = "f_" if k[0] == "f" else "s" if n[0] == "S" or n in ("ShiftRightArithmetic",) else "x"; T = {"u": "%uint", "i": "%int", "f": "%float", "b": "%bool"}[t]
    return (n, t, f"%r = Op{n} {T} %{x}0 %{x}1", f, k, tol)
def ext(n, t, f, args, k="f", tol=0):
    T = {"u": "%uint", "i": "%int", "f": "%float"}[t]; return (n, t, f"%r = OpExtInst {T} %glsl {n} {args}", f, k, tol)
nan = float("nan")
A, AB, ABC = "%f_0", "%f_0 %f_1", "%f_0 %f_1 %f_2"
S, SB, SBC = "%s0", "%s0 %s1", "%s0 %s1 %s2"
def rev(x):
    return int(f"{x:032b}"[::-1], 2)
def half(b):
    return struct.unpack("<e", struct.pack("<H", b))[0]
def wrap(x):
    return x - 2 ** 32 * math.floor(x / 2 ** 32)
def vec(body, n=2):                                         # %q: a vec2 or vec3 -> a number that depends on every part
    return body + ("\n%q0 = OpCompositeExtract %float %q 0\n%q1 = OpCompositeExtract %float %q 1\n%q2 = OpFMul %float %q1 %w3\n%r1 = OpFAdd %float %q0 %q2\n" + ("%q3 = OpCompositeExtract %float %q 2\n%q4 = OpFMul %float %q3 %w5\n%r = OpFAdd %float %r1 %q4" if n == 3 else "%r = OpCopyObject %float %r1"))
V2A, V2B = "%va = OpCompositeConstruct %v2f %f_0 %f_1\n", "%vb = OpCompositeConstruct %v2f %f_2 %f_3\n"
V3A, V3B = "%va = OpCompositeConstruct %v3f %f_0 %f_1 %f_2\n", "%vb = OpCompositeConstruct %v3f %f_3 %f_0 %f_1\n"
near = lambda x, k: math.floor(FL(x) * FL(k) + FL(.5))           # (in 32 bits: a tie may go either way)
mix2 = lambda v: v[0] + 3 * v[1] + (5 * v[2] if len(v) > 2 else 0)
def norm(v):
    l = math.sqrt(sum(x * x for x in v)); return [x / l for x in v]
R, D11 = (3e-6, 1e-6), (2e-6, 2 ** -11)
OPS = [
    op2("IAdd", "u", lambda a, b, c, d: a + b), op2("ISub", "u", lambda a, b, c, d: a - b), op2("IMul", "u", lambda a, b, c, d: a * b), op2("UDiv", "u", lambda a, b, c, d: a // b, "d"), op2("UMod", "u", lambda a, b, c, d: a % b, "d"),
    op2("SDiv", "i", lambda a, b, c, d: tdiv(s32(a), s32(b)), "d"), op2("SRem", "i", lambda a, b, c, d: s32(a) - tdiv(s32(a), s32(b)) * s32(b), "d"), op2("SMod", "i", lambda a, b, c, d: s32(a) % s32(b), "d"),
    ("UDiv by 10", "u", "%r = OpUDiv %uint %x0 %ten", lambda a, b, c, d: a // 10, "i", 0), ("UMod by 1000003", "u", "%r = OpUMod %uint %x0 %bigdiv", lambda a, b, c, d: a % 1000003, "i", 0), ("UDiv by 8", "u", "%r = OpUDiv %uint %x0 %u8", lambda a, b, c, d: a // 8, "i", 0),
    ("SDiv by -7", "i", "%r = OpSDiv %int %s0 %m7", lambda a, b, c, d: tdiv(s32(a), -7), "i", 0), ("SMod by 8", "i", "%r = OpSMod %int %s0 %i8", lambda a, b, c, d: s32(a) % 8, "i", 0),
    op2("BitwiseAnd", "u", lambda a, b, c, d: a & b), op2("BitwiseOr", "u", lambda a, b, c, d: a | b), op2("BitwiseXor", "u", lambda a, b, c, d: a ^ b), ("Not", "u", "%r = OpNot %uint %x0", lambda a, b, c, d: ~a, "i", 0),
    ("SNegate", "i", "%r = OpSNegate %int %s0", lambda a, b, c, d: -a, "i", 0), op2("ShiftLeftLogical", "u", lambda a, b, c, d: a << b, "s"), op2("ShiftRightLogical", "u", lambda a, b, c, d: a >> b, "s"),
    op2("ShiftRightArithmetic", "i", lambda a, b, c, d: s32(a) >> b, "s"),
    *[op2(n, "b", f) for n, f in dict(IEqual=lambda a, b, c, d: a == b, INotEqual=lambda a, b, c, d: a != b, UGreaterThan=lambda a, b, c, d: a > b, UGreaterThanEqual=lambda a, b, c, d: a >= b, ULessThan=lambda a, b, c, d: a < b,
      ULessThanEqual=lambda a, b, c, d: a <= b, SGreaterThan=lambda a, b, c, d: s32(a) > s32(b), SGreaterThanEqual=lambda a, b, c, d: s32(a) >= s32(b), SLessThan=lambda a, b, c, d: s32(a) < s32(b), SLessThanEqual=lambda a, b, c, d: s32(a) <= s32(b)).items()],
    *[(f"{n} with {k}", "b", f"%r = Op{n} %bool %{x}0 %{'u' if x == 'x' else 'i'}{k}", f, "i", 0) for n, x, k, f in (
        ("SGreaterThan", "s", 7, lambda a, b, c, d: s32(a) > 7), ("SLessThan", "s", 10, lambda a, b, c, d: s32(a) < 10), ("SGreaterThanEqual", "s", 0, lambda a, b, c, d: s32(a) >= 0), ("UGreaterThan", "x", 7, lambda a, b, c, d: a > 7),
        ("ULessThanEqual", "x", 31, lambda a, b, c, d: a <= 31), ("INotEqual", "x", 7, lambda a, b, c, d: a != 7))],
    *[op2(n, "b", f, "fn") for n, f in dict(FOrdEqual=lambda a, b, c, d: a == b, FUnordEqual=lambda a, b, c, d: not (a < b or a > b), FOrdNotEqual=lambda a, b, c, d: a < b or a > b, FUnordNotEqual=lambda a, b, c, d: a != b,
      FOrdLessThan=lambda a, b, c, d: a < b, FUnordLessThan=lambda a, b, c, d: not a >= b, FOrdGreaterThan=lambda a, b, c, d: a > b, FUnordGreaterThan=lambda a, b, c, d: not a <= b, FOrdLessThanEqual=lambda a, b, c, d: a <= b,
      FUnordLessThanEqual=lambda a, b, c, d: not a > b, FOrdGreaterThanEqual=lambda a, b, c, d: a >= b, FUnordGreaterThanEqual=lambda a, b, c, d: not a < b).items()],
    ("IsNan", "b", "%r = OpIsNan %bool %f_0", lambda a, b, c, d: a != a, "fn", 0), ("IsInf", "b", "%r = OpIsInf %bool %f_0", lambda a, b, c, d: abs(a) == float("inf"), "fn", 0),
    ("LogicalAnd", "b", "%r = OpLogicalAnd %bool %b0 %b1", lambda a, b, c, d: a != 0 and b > a, "i", 0), ("LogicalOr", "b", "%r = OpLogicalOr %bool %b0 %b1", lambda a, b, c, d: a != 0 or b > a, "i", 0),
    ("LogicalNot", "b", "%r = OpLogicalNot %bool %b1", lambda a, b, c, d: not b > a, "i", 0), ("LogicalEqual", "b", "%r = OpLogicalEqual %bool %b0 %b1", lambda a, b, c, d: (a != 0) == (b > a), "i", 0),
    ("LogicalNotEqual", "b", "%r = OpLogicalNotEqual %bool %b0 %b1", lambda a, b, c, d: (a != 0) != (b > a), "i", 0), ("Select", "u", "%r = OpSelect %uint %b1 %x2 %x3", lambda a, b, c, d: c if b > a else d, "i", 0),
    ("Select of floats", "f", "%b = OpFOrdLessThan %bool %f_0 %f_1\n%r = OpSelect %float %b %f_2 %f_3", lambda a, b, c, d: c if a < b else d, "f", 0),
    ("Any, All", "b", "%q = OpCompositeConstruct %v2b %b0 %b1\n%qa = OpAny %bool %q\n%qb = OpAll %bool %q\n%r = OpLogicalNotEqual %bool %qa %qb", lambda a, b, c, d: (a != 0) != (b > a), "i", 0),
    ("BitFieldInsert", "u", "%r = OpBitFieldInsert %uint %x0 %x1 %x2 %x3", lambda a, b, c, d: a & ~((1 << d) - 1 << c) | (b & (1 << d) - 1) << c, "bf", 0),
    ("BitFieldUExtract", "u", "%r = OpBitFieldUExtract %uint %x0 %x2 %x3", lambda a, b, c, d: a >> c & (1 << d) - 1, "bf", 0),
    *((f"{n} of halves", "i", "".join(f"%h{j} = OpShiftLeftLogical %int %s{j} %i16\n%q{j} = OpShiftRightArithmetic %int %{'h' if j != 1 else 's'}{j} %i16\n" for j in range(3)) +
       f"%t0 = OpExtInst %int %glsl {n} %q0 %q1\n%t1 = OpExtInst %int %glsl {n} %q2 %q0\n%t2 = OpExtInst %int %glsl {n} %t1 %t0\n%r = OpIAdd %int %t2 {k}",
       lambda a, b, c, d, g=g, k=k: g(s32(a << 16 & 0xFFFFFFFF) >> 16, s32(b) >> 16, s32(c << 16 & 0xFFFFFFFF) >> 16) + (0 if k == "%i0" else 32768), "i", 0) for n, g in (("SMin", min), ("SMax", max)) for k in ("%i0", "%i32k")),
    ("BitFieldSExtract", "i", "%r = OpBitFieldSExtract %int %s0 %x2 %x3", lambda a, b, c, d: ((a >> c & (1 << d) - 1) ^ (1 << d >> 1)) - (1 << d >> 1), "bf", 0),
    ("BitReverse", "u", "%r = OpBitReverse %uint %x0", lambda a, b, c, d: rev(a), "i", 0), ("BitCount", "u", "%r = OpBitCount %uint %x0", lambda a, b, c, d: a.bit_count(), "i", 0),
    *[(n, "u", f"%q = Op{n} %s2u {x}\n%q0 = OpCompositeExtract %uint %q 0\n%q1 = OpCompositeExtract %uint %q 1\n%q2 = OpIMul %uint %q1 %u3\n%r = OpBitwiseXor %uint %q0 %q2", f, "i", 0) for n, x, f in (
        ("UMulExtended", "%x0 %x1", lambda a, b, c, d: (a * b) % 2 ** 32 ^ (a * b >> 32) * 3 % 2 ** 32), ("SMulExtended", "%s0 %s1", lambda a, b, c, d: (s32(a) * s32(b)) % 2 ** 32 ^ (s32(a) * s32(b) >> 32) * 3 % 2 ** 32),
        ("IAddCarry", "%x0 %x1", lambda a, b, c, d: (a + b) % 2 ** 32 ^ (a + b >> 32) * 3), ("ISubBorrow", "%x0 %x1", lambda a, b, c, d: (a - b) % 2 ** 32 ^ (a < b) * 3))],
    op2("FAdd", "f", lambda a, b, c, d: a + b, "f"), op2("FSub", "f", lambda a, b, c, d: a - b, "f"), op2("FMul", "f", lambda a, b, c, d: a * b, "f"), op2("FDiv", "f", lambda a, b, c, d: a / b, "f", (3e-7, 0)),
    ("FNegate", "f", "%r = OpFNegate %float %f_0", lambda a, b, c, d: -a, "f", 0), op2("FMod", "f", lambda a, b, c, d: a - b * math.floor(a / b), "fm", (0, 3e-4)), op2("FRem", "f", lambda a, b, c, d: math.fmod(a, b), "fm", (0, 3e-4)),
    ("ConvertFToS", "i", "%r = OpConvertFToS %int %f_0", lambda a, b, c, d: int(a), "f", 0), ("ConvertFToU", "u", "%q = OpExtInst %float %glsl FAbs %f_0\n%r = OpConvertFToU %uint %q", lambda a, b, c, d: int(abs(a)), "f", 0),
    ("ConvertSToF", "f", "%r = OpConvertSToF %float %s0", lambda a, b, c, d: s32(a), "i", 0), ("ConvertUToF", "f", "%r = OpConvertUToF %float %x0", lambda a, b, c, d: a, "i", 0),
    ("QuantizeToF16", "f", "%r = OpQuantizeToF16 %float %f_0", lambda a, b, c, d: a, "f1", (1.1e-3, 1e-7)),
    *[ext(n, "f", f, A, k, t) for n, f, k, t in (
        ("FAbs", lambda a, b, c, d: abs(a), "f", 0), ("FSign", lambda a, b, c, d: (a > 0) - (a < 0), "f", 0), ("Floor", lambda a, b, c, d: math.floor(a), "f", 0), ("Ceil", lambda a, b, c, d: math.ceil(a), "f", 0),
        ("Trunc", lambda a, b, c, d: int(a), "f", 0), ("RoundEven", lambda a, b, c, d: round(a), "f", 0), ("Fract", lambda a, b, c, d: a - math.floor(a), "f1", (0, 1e-7)), ("Radians", lambda a, b, c, d: math.radians(a), "f", (3e-7, 0)),
        ("Degrees", lambda a, b, c, d: math.degrees(a), "f", (3e-7, 0)), ("Sin", lambda a, b, c, d: math.sin(a), "f1", (0, 2e-6)), ("Cos", lambda a, b, c, d: math.cos(a), "f1", (0, 2e-6)), ("Tan", lambda a, b, c, d: math.tan(a), "f0", (6e-6, 1e-6)),
        ("Asin", lambda a, b, c, d: math.asin(a), "f0", (3e-6, 1e-6)), ("Acos", lambda a, b, c, d: math.acos(a), "f0", (3e-6, 1e-6)), ("Atan", lambda a, b, c, d: math.atan(a), "f", R), ("Sinh", lambda a, b, c, d: math.sinh(a), "f1", (1e-5, 1e-6)),
        ("Cosh", lambda a, b, c, d: math.cosh(a), "f1", (1e-5, 0)), ("Tanh", lambda a, b, c, d: math.tanh(a), "f1", (3e-6, 1e-6)), ("Asinh", lambda a, b, c, d: math.asinh(a), "f1", R), ("Atanh", lambda a, b, c, d: math.atanh(a), "f0", (6e-6, 1e-6)),
        ("Exp", lambda a, b, c, d: math.exp(a), "f1", (1e-5, 0)), ("Exp2", lambda a, b, c, d: 2.0 ** a, "fe", (2e-6, 0)), ("Log", lambda a, b, c, d: math.log(a), "fp", (6e-7, 3e-7)), ("Log2", lambda a, b, c, d: math.log2(a), "fp", (6e-7, 3e-7)),
        ("Sqrt", lambda a, b, c, d: math.sqrt(a), "fp", (6e-7, 0)), ("InverseSqrt", lambda a, b, c, d: 1 / math.sqrt(a), "fp", (6e-7, 0)))],
    ext("Acosh", "f", lambda a, b, c, d: math.acosh(1 + abs(a)), "%q", "f1", (3e-5, 3e-4)), ext("Atan2", "f", lambda a, b, c, d: math.atan2(a, b), AB, "f", R), ext("Pow", "f", lambda a, b, c, d: a ** b, AB, "fpw", (3e-5, 0)),
    ext("FMin", "f", lambda a, b, c, d: min(a, b), AB), ext("FMax", "f", lambda a, b, c, d: max(a, b), AB), ext("FClamp", "f", lambda a, b, c, d: min(max(a, 0), 1), "%f_0 %f0 %f1"), ext("FMix", "f", lambda a, b, c, d: a + (b - a) * c, ABC, "f1", R),
    ext("Step", "f", lambda a, b, c, d: b >= a, AB), ext("SmoothStep", "f", lambda a, b, c, d: (lambda t: t * t * (3 - 2 * t))(min(max(c, 0), 1)), "%f0 %f1 %f_2", "f1", R), ext("Fma", "f", lambda a, b, c, d: a * b + c, ABC, "f1", R),
    ext("Ldexp", "f", lambda a, b, c, d: a * 32, "%f_0 %i5"), ext("SAbs", "i", lambda a, b, c, d: abs(s32(a)), S, "i"), ext("SSign", "i", lambda a, b, c, d: (s32(a) > 0) - (s32(a) < 0), S, "i"),
    ext("UMin", "u", lambda a, b, c, d: min(a, b), "%x0 %x1", "i"), ext("UMax", "u", lambda a, b, c, d: max(a, b), "%x0 %x1", "i"), ext("SMin", "i", lambda a, b, c, d: min(s32(a), s32(b)), SB, "i"), ext("SMax", "i", lambda a, b, c, d: max(s32(a), s32(b)), SB, "i"),
    ext("UClamp", "u", lambda a, b, c, d: min(max(a, 5), 10), "%x0 %u5 %ten", "i"), ext("SClamp", "i", lambda a, b, c, d: min(max(s32(a), -7), 9), "%s0 %m7 %i9", "i"),
    ext("FindILsb", "i", lambda a, b, c, d: (a & -a).bit_length() - 1, S, "i"), ext("FindUMsb", "i", lambda a, b, c, d: a.bit_length() - 1, "%x0", "i"), ext("FindSMsb", "i", lambda a, b, c, d: (a ^ (0xFFFFFFFF if a >> 31 else 0)).bit_length() - 1, S, "i"),
    ("Modf", "f", "%q = OpExtInst %float %glsl Modf %f_0 %var\n%q1 = OpLoad %float %var\n%q2 = OpFMul %float %q1 %fh\n%r = OpFAdd %float %q %q2", lambda a, b, c, d: a - int(a) + int(a) / 2, "f1", (1e-6, 1e-6)),
    ("FrexpStruct", "f", "%q = OpExtInst %sfi %glsl FrexpStruct %f_0\n%q0 = OpCompositeExtract %float %q 0\n%q1 = OpCompositeExtract %int %q 1\n%q2 = OpConvertSToF %float %q1\n%r = OpFAdd %float %q0 %q2", lambda a, b, c, d: sum(math.frexp(a)), "f", (1e-7, 0)),
    *[(n, "u", V2A + f"%r = OpExtInst %uint %glsl {n} %va", f, "f0", 0) for n, f in (("PackSnorm2x16", lambda a, b, c, d: (near(a, 32767) & 0xFFFF) | (near(b, 32767) & 0xFFFF) << 16),
        ("PackUnorm2x16", lambda a, b, c, d: near(max(a, 0), 65535) | near(max(b, 0), 65535) << 16))],
    ("Pack, unpack half", "f", V2A + "%h = OpExtInst %uint %glsl PackHalf2x16 %va\n" + vec("%q = OpExtInst %v2f %glsl UnpackHalf2x16 %h"), lambda a, b, c, d: a + 3 * b, "f1", (0, .035)),
    ("Pack, unpack Unorm4x8", "f", "%z = OpCompositeConstruct %v4f %f_0 %f_1 %f_2 %f_3\n%h = OpExtInst %uint %glsl PackUnorm4x8 %z\n%y = OpExtInst %v4f %glsl UnpackUnorm4x8 %h\n%r = OpDot %float %y %z",
        lambda a, b, c, d: sum(round(max(x, 0) * 255) / 255 * x for x in (a, b, c, d)), "f0", (0, 1e-6)),
    ("Pack, unpack Snorm4x8", "f", "%z = OpCompositeConstruct %v4f %f_0 %f_1 %f_2 %f_3\n%h = OpExtInst %uint %glsl PackSnorm4x8 %z\n%y = OpExtInst %v4f %glsl UnpackSnorm4x8 %h\n%r = OpDot %float %y %z", lambda a, b, c, d: sum(round(x * 127) / 127 * x for x in (a, b, c, d)), "f0", (0, 1e-6)),
    ("Dot", "f", V2A + V2B + "%r = OpDot %float %va %vb", lambda a, b, c, d: a * c + b * d, "f1", (0, 3e-5)), ("Length", "f", V3A + "%r = OpExtInst %float %glsl Length %va", lambda a, b, c, d: math.sqrt(a * a + b * b + c * c), "f1", R),
    ("Distance", "f", V2A + V2B + "%r = OpExtInst %float %glsl Distance %va %vb", lambda a, b, c, d: math.hypot(a - c, b - d), "f1", R), ("Normalize", "f", V3A + vec("%q = OpExtInst %v3f %glsl Normalize %va", 3), lambda a, b, c, d: mix2(norm((a, b, c))), "f1", R),
    ("Cross", "f", V3A + V3B + vec("%q = OpExtInst %v3f %glsl Cross %va %vb", 3), lambda a, b, c, d: b * b - c * a + 3 * (c * d - a * b) + 5 * (a * a - b * d), "f1", (0, 2e-3)),
    ("Reflect", "f", V2A + V2B + vec("%q = OpExtInst %v2f %glsl Reflect %va %vb"), lambda a, b, c, d: (lambda k: a - k * c + 3 * (b - k * d))(2 * (a * c + b * d)), "f1", (3e-6, 5e-2)),
    ("Refract", "f", V2A + V2B + "%n1 = OpExtInst %v2f %glsl Normalize %va\n%n2 = OpExtInst %v2f %glsl Normalize %vb\n" + vec("%q = OpExtInst %v2f %glsl Refract %n1 %n2 %fh"),
        lambda a, b, c, d: (lambda i, n: (lambda e: (lambda t: mix2([.5 * i[j] - t * n[j] for j in (0, 1)]))(.5 * e + math.sqrt(1 - .25 * (1 - e * e))))(i[0] * n[0] + i[1] * n[1]))(norm((a, b)), norm((c, d))), "f1", (0, 6e-6)),
    ("FaceForward", "f", V2A + V2B + vec("%q = OpExtInst %v2f %glsl FaceForward %va %vb %va"), lambda a, b, c, d: (a + 3 * b) * (1 if a * c + b * d < 0 else -1), "f1", (0, 2e-5)),
    ("VectorTimesScalar", "f", V2A + vec("%q = OpVectorTimesScalar %v2f %va %f_2"), lambda a, b, c, d: (a + 3 * b) * c, "f1", (0, 1e-4)),
    *[(n, "f", V2A + V2B + "%m = OpCompositeConstruct %m2 %va %vb\n" + t, f, "f1", (3e-6, 3e-3)) for n, t, f in (
        ("MatrixTimesVector", vec("%q = OpMatrixTimesVector %v2f %m %vb"), lambda a, b, c, d: a * c + c * d + 3 * (b * c + d * d)), ("VectorTimesMatrix", vec("%q = OpVectorTimesMatrix %v2f %vb %m"), lambda a, b, c, d: c * a + d * b + 3 * (c * c + d * d)),
        ("Transpose", "%t = OpTranspose %m2 %m\n" + vec("%q = OpMatrixTimesVector %v2f %t %vb"), lambda a, b, c, d: c * a + d * b + 3 * (c * c + d * d)), ("Determinant", "%r = OpExtInst %float %glsl Determinant %m", lambda a, b, c, d: a * d - b * c),
        ("MatrixTimesMatrix", "%t = OpMatrixTimesMatrix %m2 %m %m\n" + vec("%q = OpCompositeExtract %v2f %t 1"), lambda a, b, c, d: a * c + c * d + 3 * (b * c + d * d)), ("MatrixTimesScalar", "%t = OpMatrixTimesScalar %m2 %m %f_0\n" + vec("%q = OpCompositeExtract %v2f %t 1"), lambda a, b, c, d: a * c + 3 * a * d),
        ("OuterProduct", "%t = OpOuterProduct %m2 %va %vb\n" + vec("%q = OpCompositeExtract %v2f %t 1"), lambda a, b, c, d: d * a + 3 * d * b), ("MatrixInverse 2", "%t = OpExtInst %m2 %glsl MatrixInverse %m\n%k1 = OpMatrixTimesMatrix %m2 %t %m\n%k2 = OpMatrixTimesScalar %m2 %k1 %f1\n%d = OpExtInst %float %glsl Determinant %k2\n%r = OpCopyObject %float %d", lambda a, b, c, d: 1))],
    ("MatrixInverse 3", "f", "%k1 = OpCompositeConstruct %v3f %w5 %f_0 %f_1\n%k2 = OpCompositeConstruct %v3f %f_2 %w5 %f_3\n%k3 = OpCompositeConstruct %v3f %f_1 %f_0 %w5\n%m = OpCompositeConstruct %m3 %k1 %k2 %k3\n%t = OpExtInst %m3 %glsl MatrixInverse %m\n%o = OpMatrixTimesMatrix %m3 %m %t\n"
        + V3A + vec("%q = OpMatrixTimesVector %v3f %o %va", 3), lambda a, b, c, d: a + 3 * b + 5 * c, "f0", (0, 1e-5)),
    ("VectorShuffle", "f", V3A + V3B + vec("%q = OpVectorShuffle %v3f %va %vb 3 1 0", 3), lambda a, b, c, d: d + 3 * b + 5 * a, "f1", (0, 1e-4)), ("CompositeInsert", "f", V2A + vec("%q = OpCompositeInsert %v2f %f_3 %va 1"), lambda a, b, c, d: a + 3 * d, "f1", (0, 1e-4)),
    ("VectorExtractDynamic", "f", "%z = OpCompositeConstruct %v4f %f_0 %f_1 %f_2 %f_3\n%k = OpBitwiseAnd %uint %idx %u3\n%r = OpVectorExtractDynamic %float %z %k", None, "f", 0), ("VectorInsertDynamic", "f", V2A + "%k = OpBitwiseAnd %uint %idx %u1\n" + vec("%q = OpVectorInsertDynamic %v2f %va %f0 %k"), None, "f1", (0, 1e-4)),
]
OPS = [(n, t, b if n != "Acosh" else "%qa = OpExtInst %float %glsl FAbs %f_0\n%q = OpFAdd %float %qa %f1\n" + b, f, k, tol) for n, t, b, f, k, tol in OPS]


def source(op):
    n, t, body, *_ = op
    r = {"u": ("", "%r"), "i": ("\n%ru = OpBitcast %uint %r", "%ru"), "f": ("\n%ru = OpBitcast %uint %r", "%ru"), "b": ("\n%ru = OpSelect %uint %r %u1 %u0", "%ru")}[t]
    return HEAD + "%w3 = OpConstant %float 3.0\n%w5 = OpConstant %float 5.0\n" + BODY.format(vars="%var = OpVariable %pff Function", body=body + r[0], res=r[1])


def inputs(k, n, rnd):
    """n rows of 4 numbers (32 bits)"""
    edge = [0, 1, 2, 7, 10, 31, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0xFFFFFFF9, 0x00010000, 0xAAAAAAAA]
    w = lambda: rnd.choice(edge) if rnd.random() < .4 else rnd.getrandbits(rnd.choice((8, 16, 32)))
    sg = lambda x: x * rnd.choice((1, -1))
    fl = {"f": lambda: sg(rnd.uniform(.5, 2) * 2.0 ** rnd.randint(-10, 20)) if rnd.random() < .9 else float(rnd.randint(-9, 9) or 1) / 2, "fn": lambda: rnd.choice((0.0, -0.0, 1.0, nan, float("inf"), -float("inf"), rnd.uniform(-2, 2))), "f1": lambda: sg(rnd.uniform(.01, 10)),
          "f0": lambda: sg(rnd.uniform(.001, .99)), "fe": lambda: rnd.uniform(-120, 127), "fp": lambda: rnd.uniform(.5, 2) * 2.0 ** rnd.randint(-60, 60), "fm": lambda: sg(rnd.uniform(1, 100)), "fpw": lambda: rnd.uniform(.05, 9)}
    out = []
    while len(out) < n:
        if k[0] == "f":
            r = [b_of(fl[k]()) for _ in range(4)]
        elif k == "bf":
            o = rnd.randint(0, 31); r = [w(), w(), o, rnd.randint(0, 32 - o)]
        else:
            r = [w(), w(), w(), w()]
            if k == "s":
                r[1] &= 31
            if k == "d":
                r[1] = r[1] or 1
                if r[0] == 0x80000000 and r[1] == 0xFFFFFFFF:
                    continue
        out.append(r)
    return out


def check(job):
    """-> (runs, what differs)"""
    k, n, seed, target = job; import random
    op = OPS[k]; name, t, body, f, kind, tol = op; rnd = random.Random(seed); rows = inputs(kind, n, rnd)
    if target == "138k" and kind[0] == "f":                 # (its F registers cannot hold more)
        rows = [[x & 0xFFFFFFC0 for x in r] for r in rows]
    try:
        sh = spv.compile(spirv.assemble(source(op)), target=target, threads=n)
    except spirv.Err as e:
        return 1, [f"{name}: {e}"], 0
    mem = np.zeros(8 * n + 64, U); mem[: 4 * n] = np.array(rows, U).ravel(); const = np.zeros(1024, U); d = sh.info["descriptors"]
    const[d[0, 0] // 4: d[0, 0] // 4 + 2] = 0, 16 * n; const[d[0, 1] // 4: d[0, 1] // 4 + 2] = 16 * n, 4 * n; bad = []
    for fp18 in (True,) if target == "138k" else (False, True) if t in "ui" and kind in "di" else (False,):      # (integers have to be right with the F registers of today too)
        m = sim32.Machine(k138.through_words(sh.text)[0] if target == "138k" else sh.text, mem, const, frame=sh.info["frame"], fp18=fp18, k138=sh.info if target == "138k" else None); m.run(n, dict(wgx=np.arange(n), wgy=0, wgz=0, lidx=0), warp=n)
        for j, r in enumerate(rows):
            a = [f_of(x) for x in r] if kind[0] == "f" else r; got = int(mem[4 * n + j])
            if name == "VectorExtractDynamic":
                want = a[j & 3]
            elif name == "VectorInsertDynamic":
                want = 3 * a[1] if j & 1 == 0 else a[0]
            else:
                want = f(*a)
            if t == "f":
                g = f_of(got); w = f_of(b_of(want)); ok = g == w or w != w and g != g or tol and abs(g - want) <= (tol[0] * abs(want) + tol[1]) * (100 if target == "138k" else 1)
                if target == "138k" and not tol:            # (what is exact elsewhere: rounded once to 18 bits)
                    w = float(sim32.once(np.array([want], np.float64))[0]); ok = g == w or w != w and g != g
            else:
                w = int(want) & 0xFFFFFFFF; g = got; ok = g == w
                if target == "138k" and name in ("PackSnorm2x16", "PackUnorm2x16"):      # (18 bits: the last of 16 may be off by 1)
                    ok = all(((g >> k) - (w >> k) + 1 & 0xFFFF) <= 2 for k in (0, 16))
            if not ok and not (target == "138k" and kind == "fn" and name[:3] in ("FOr", "FUn") and any(x != x for x in a)):      # (its comparisons do not know NaN)
                bad.append(f"{name}: {[float(f'{x:.9g}') for x in a] if kind[0] == 'f' else [hex(x) for x in a]} -> {g!r}, not {want if t == 'f' else w!r}")
    return n, bad, sh.info["instructions"]
