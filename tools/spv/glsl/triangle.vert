#version 450
vec2 at[3] = vec2[](vec2(0.0, -0.5), vec2(0.5, 0.5), vec2(-0.5, 0.5));
layout(location = 0) out vec3 c;
void main() { gl_Position = vec4(at[gl_VertexIndex], 0.0, 1.0); c = vec3(gl_VertexIndex == 0, gl_VertexIndex == 1, gl_VertexIndex == 2); }
