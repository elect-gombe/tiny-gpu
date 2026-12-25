#version 450
#extension GL_EXT_demote_to_helper_invocation : require
#extension GL_EXT_control_flow_attributes : enable
layout(location = 0) in vec3 v;
layout(location = 0) out vec3 color;
void main() {
    if (v.x < 0.3) demote;
    float t = v.y * v.z; [[unroll]] for (int i = 0; i < 2; i++) t = t * 0.5 + v.x;
    color = vec3(abs(dFdx(t)), fwidthCoarse(t), v.z) * 4.0; if (v.z > 0.7) discard;
}
