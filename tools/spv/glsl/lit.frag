#version 450
struct Light { vec3 dir; float power; vec3 color; };
layout(std140, set = 0, binding = 0) uniform Scene { vec4 eye; mat3 turn; Light lights[3]; int count; };
layout(push_constant) uniform Material { vec3 base; float shine; };
layout(location = 0) in Vary { vec3 normal; vec3 pos; } i;
layout(location = 0) out vec4 color;
vec3 shade(in Light l, vec3 n, vec3 v, inout float spec) {
    float d = dot(n, l.dir); if (d <= 0.0) return vec3(0);
    vec3 r = reflect(-l.dir, n); spec += pow(max(dot(r, v), 0.0), shine) * l.power;
    return l.color * d * l.power;
}
void main() {
    vec3 n = normalize(turn * i.normal), v = normalize(eye.xyz - i.pos); if (!gl_FrontFacing) n = -n;
    vec3 c = base * 0.1; float spec = 0.0;
    for (int k = 0; k < count; k++) c += base * shade(lights[k], n, v, spec);
    c = mix(c, vec3(1.0), smoothstep(0.2, 1.0, spec)); color = vec4(pow(clamp(c, 0.0, 1.0), vec3(1.0 / 2.2)), 1.0);
}
