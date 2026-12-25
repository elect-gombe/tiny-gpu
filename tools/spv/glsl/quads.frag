#version 450
// Differences to the neighbours, with their signs, of values made before and after a discard: in a function, in a loop, in an if
layout(location = 0) noperspective in vec2 p;
layout(location = 1) flat in int mode;
layout(location = 2) in float a;
layout(location = 0) out vec4 color;
float edge(float v, float least) { if (v < least) discard; return v * 2.0; }
void main() {
    float q = p.x * p.y + 0.25 * p.x, e = edge(a, 0.1), n = 0.0;
    for (int i = 0; i < 4; i++) { if (a * float(i + 1) > 3.3) discard; n += a; }
    float late = e * p.x + p.y; vec2 dq, dl; dq.x = dFdx(q); dl.x = dFdxFine(late); dq.y = dFdy(q); dl.y = dFdy(late);      // (both values are on their way at once)
    if (mode == 1) dq = dq.yx;
    if (mode == 2) { if (p.x > 0.9) discard; dl = -dl; }
    color = vec4(dq.x + 0.5, dl + 0.5, n * 0.25); gl_FragDepth = fwidth(late + q);
}
