#version 450
layout(location = 0) in vec3 pos;
layout(location = 1) in vec3 normal;
layout(location = 2) in vec2 uv;
layout(location = 3) in uvec4 bone;
layout(location = 4) in vec4 weight;
layout(set = 0, binding = 0) uniform U { mat4 viewproj; layout(row_major) mat4 world; vec3 light; float k; };
layout(set = 0, binding = 1) readonly buffer Bones { mat4 bones[]; };
layout(location = 0) out vec2 o_uv;
layout(location = 1) out float o_light;
layout(location = 2) flat out uint o_id;
void main() {
    mat4 m = mat4(0);
    for (int i = 0; i < 4; i++) { if (weight[i] == 0) continue; m += bones[bone[i]] * weight[i]; }
    vec4 p = world * (m * vec4(pos, 1)); gl_Position = viewproj * p; o_uv = uv;
    o_light = max(dot(normalize(mat3(m) * normal), light), 0) * k; o_id = gl_InstanceIndex;
}
