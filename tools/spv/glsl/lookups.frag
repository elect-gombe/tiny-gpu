#version 450
layout(set = 0, binding = 0) uniform texture2D t;
layout(set = 0, binding = 1) uniform sampler s;
layout(set = 0, binding = 2) uniform sampler2D near[2];
layout(set = 0, binding = 4) uniform usampler2D ids;
layout(set = 0, binding = 5) uniform sampler2DShadow depth;
layout(location = 0) in vec2 uv;
layout(constant_id = 0) const uint what = 0;              // (a program of its own for each)
layout(location = 0) out vec4 color;
vec4 row(sampler2D i, vec2 c, int n) { vec4 r = vec4(0); for (int k = 0; k < n; k++) r += texelFetch(i, ivec2(k, int(c.y * 4.0)), 0); return r / float(n); }
vec4 two(sampler2D i, vec2 c) { return row(i, c, 2) * 0.5 + row(near[1], c.yx, 3) * 0.5; }
float shade(sampler2DShadow d, vec3 c) { return texture(d, c); }
void main() {
    ivec2 size = textureSize(ids, 0), at = ivec2(gl_FragCoord.xy) % size;
    switch (what) {
    case 0u: color = textureLod(sampler2D(t, s), uv, 0.0); break;
    case 1u: color = textureOffset(near[1], uv, ivec2(1, -1)); break;
    case 2u: color = textureGather(near[0], uv, 1); break;
    case 3u: color = textureProj(sampler2D(t, s), vec3(uv * 1.5, 1.5)); break;
    case 4u: color = texelFetch(near[0], at + ivec2(1, 0), 0); break;
    case 5u: { uint k = texelFetch(ids, at, 0).x; color = vec4(k & 255u, k >> 8 & 255u, k >> 16 & 255u, 255u) / 255.0; break; }
    case 7u: color = two(near[0], uv); break;                // images as arguments
    case 8u: { const ivec2 o[4] = ivec2[](ivec2(0, 0), ivec2(1, 2), ivec2(-1, 0), ivec2(2, -1)); color = textureGatherOffsets(near[0], uv, o, 2); break; }
    case 9u: color = textureGather(depth, uv, 0.5) * 0.75 + shade(depth, vec3(uv, 0.25)) * 0.125 + textureProj(depth, vec4(uv, 0.75, 1.0) * 2.0) * 0.125; break;
    case 10u: color = texture(near[at.x & 1], uv); break;    // an image chosen at run time
    case 11u: color = vec4(textureQueryLod(near[0], uv) * 0.1 + 0.5, textureQueryLevels(near[0]), 1.0); break;
    default: color = texture(near[1], uv * 2.0) * 0.5 + texture(sampler2D(t, s), uv.yx) * 0.5;
    }
}
