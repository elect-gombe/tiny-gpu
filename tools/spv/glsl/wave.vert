#version 450
layout(location = 0) in vec4 a_pos;
layout(location = 1) in vec3 a_normal;
layout(location = 2) in vec4 a_color;
layout(set = 0, binding = 0) uniform U { mat4 vp; mat4 model[2]; float time; vec2 size; };
layout(location = 0) out Vary { vec3 normal; vec2 uv; } o;
layout(location = 2) out vec4 o_color;
layout(location = 3) out float o_more[2];
out gl_PerVertex { vec4 gl_Position; float gl_PointSize; };
const vec2 corner[4] = vec2[](vec2(0, 0), vec2(1, 0), vec2(0, 1), vec2(1, 1));
void main() {
    mat4 m = model[gl_InstanceIndex & 1]; vec4 w = m * a_pos; w.y += sin(w.x * 2.0 + time) * 0.25 + cos(w.z + time) * 0.125;
    gl_Position = vp * w; gl_PointSize = 1.0 + float(gl_VertexIndex % 3);
    o.normal = transpose(inverse(mat3(m))) * a_normal; o.uv = corner[gl_VertexIndex & 3] * size; o_color = a_color.bgra;
    o_more[0] = length(w.xyz); o_more[1] = atan(w.y, w.x);
}
