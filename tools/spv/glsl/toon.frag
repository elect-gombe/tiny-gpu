#version 450
layout(location = 0) in vec2 uv;
layout(location = 1) in float light;
layout(location = 2) flat in uint id;
layout(location = 3) in vec3 place;
layout(location = 0) out vec4 color;
layout(set = 1, binding = 0) uniform sampler2D tex;
layout(set = 1, binding = 1) uniform sampler2DShadow map;
layout(push_constant) uniform P { vec4 tint[2]; float limit; };
void main() {
    vec4 c = texture(tex, uv); if (c.a < 0.5) discard;
    float s = 1.0; if (light > 0.0) s = texture(map, place);
    float b = light * s < limit ? 0.625 : 1.0; color = vec4(c.rgb * b * tint[id & 1u].rgb, c.a);
    if (fwidth(uv.x) > 0.25) color = vec4(1, 0, 1, 1);
}
