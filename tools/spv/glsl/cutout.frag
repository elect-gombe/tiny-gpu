#version 450
// Discards where a pixel might never come out again: in a loop that is left by return only, in a function called from a loop, in both branches of an if
layout(constant_id = 0) const bool DIFFERENCE = false;
layout(push_constant) uniform P { int n; };
layout(location = 0) in vec2 v;
layout(location = 0) out vec3 color;
float find(float x) { while (true) { if (x > 0.9) discard; x += 0.15; if (x > 0.65 && x < 0.8) return x; } }
void check(int k) { if (v.y * float(k) > 0.5) { if (k == 1) discard; else discard; } }
void main() {
    float r = find(v.x); for (int k = 0; k < n; k++) check(k);
    if (v.y > 0.6 || v.y < 0.1) discard;
    color = vec3(r, v.y, 0.5); if (DIFFERENCE) color.z += dFdx(v.x * v.y) * 8.0;
}
