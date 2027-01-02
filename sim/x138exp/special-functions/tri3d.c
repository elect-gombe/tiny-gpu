/* tri3d SCENE OUT.ppm : typical 3D pixel programs, 640 x 480, OpenGL ES 2 without a window: 0 a ring of triangles in Blinn-Phong light (three normalize, a pow), 1 water: waves from sines in every pixel, its normal, a mirrored sky, fog by exp,
 * 2 metal and rough balls' light (GGX, one light) with a tone curve and the power 1 / 2.2, 3 vertices moved by sines, light by vertex */
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES2/gl2.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
enum { W = 640, H = 480, A = 40, B = 20 };
static GLuint sh(GLenum t, const char *s) { GLuint o = glCreateShader(t); GLint ok; char l[4000]; glShaderSource(o, 1, &s, 0); glCompileShader(o); glGetShaderiv(o, GL_COMPILE_STATUS, &ok); if (!ok) { glGetShaderInfoLog(o, 4000, 0, l); puts(l); exit(1); } return o; }
static const char *VS = "attribute vec3 pos, nor; varying vec3 n, p; void main() { n = nor; p = pos; gl_Position = vec4(pos.x * 0.75, pos.y, (pos.z * 11.0 + 20.0) / 30.0, pos.z + 3.0) * vec4(2.2, 2.2, 1.0, 1.0); }";
static const char *VW = "attribute vec3 pos, nor; varying vec3 n, p; void main() { float a = sin(pos.x * 5.0 + 1.0) * 0.1, b = cos(pos.y * 4.0) * 0.1; vec3 q = pos + nor * (a + b); vec3 m = normalize(nor + vec3(cos(pos.x * 5.0 + 1.0) * 0.5, -sin(pos.y * 4.0) * 0.4, 0.0));"
	" n = vec3(max(dot(m, normalize(vec3(0.4, 0.6, -0.7))), 0.0)); p = m; gl_Position = vec4(q.x * 0.75, q.y, (q.z * 11.0 + 20.0) / 30.0, q.z + 3.0) * vec4(2.2, 2.2, 1.0, 1.0); }";
static const char *FS[] = {
	"precision highp float; varying vec3 n, p; void main() { vec3 N = normalize(n), L = normalize(vec3(1.0, 2.0, -2.0) - p), V = normalize(vec3(0.0, 0.0, -3.0) - p), H = normalize(L + V); float d = max(dot(N, L), 0.0), s = pow(max(dot(N, H), 0.0), 32.0);"
	" gl_FragColor = vec4(vec3(0.1, 0.05, 0.05) + d * vec3(0.7, 0.3, 0.2) + s * vec3(0.6), 1.0); }",
	"precision highp float; varying vec3 n, p; void main() { vec2 q = p.xy * 3.0 + n.xy; vec2 g = vec2(0.0); g += vec2(0.8, 0.6) * cos(dot(q, vec2(0.8, 0.6)) * 4.0 + 1.0) * 0.30; g += vec2(-0.5, 0.86) * cos(dot(q, vec2(-0.5, 0.86)) * 7.0 + 2.0) * 0.18; g += vec2(0.1, -0.99) * cos(dot(q, vec2(0.1, -0.99)) * 11.0) * 0.1;"
	" vec3 N = normalize(vec3(-g, -1.0)), V = normalize(p - vec3(0.0, 0.0, -3.0)), R = reflect(V, N); float f = 0.02 + 0.98 * pow(1.0 - max(dot(-V, N), 0.0), 5.0), fog = exp(-0.4 * length(p - vec3(0.0, 0.0, -3.0)));"
	" vec3 c = mix(vec3(0.02, 0.15, 0.25), mix(vec3(0.8, 0.85, 0.9), vec3(0.2, 0.4, 0.8), max(R.y, 0.0)), f); gl_FragColor = vec4(mix(vec3(0.7, 0.75, 0.8), c, fog), 1.0); }",
	"precision highp float; varying vec3 n, p; void main() { vec3 N = normalize(n), L = normalize(vec3(1.0, 2.0, -2.0) - p), V = normalize(vec3(0.0, 0.0, -3.0) - p), H = normalize(L + V); float r = 0.3 + 0.4 * step(0.0, p.y), a = r * r, a2 = a * a; float nl = max(dot(N, L), 0.0), nv = max(dot(N, V), 0.001), nh = max(dot(N, H), 0.0), vh = max(dot(V, H), 0.0);"
	" float k = nh * nh * (a2 - 1.0) + 1.0, D = a2 / (3.14159 * k * k), G = 0.5 / (nl * sqrt(nv * nv * (1.0 - a2) + a2) + nv * sqrt(nl * nl * (1.0 - a2) + a2) + 0.0001); vec3 F0 = vec3(0.9, 0.6, 0.3), F = F0 + (1.0 - F0) * pow(1.0 - vh, 5.0);"
	" vec3 c = (F * D * G * 3.0 + vec3(0.05, 0.03, 0.02)) * nl + vec3(0.03); c = c / (c + 1.0) * 1.6; gl_FragColor = vec4(pow(c, vec3(1.0 / 2.2)), 1.0); }",
	"precision highp float; varying vec3 n, p; void main() { gl_FragColor = vec4(n * vec3(0.9, 0.7, 0.5) + 0.1 + 0.05 * p, 1.0); }" };
int main(int argc, char **argv)
{
	int k = atoi(argv[1]), i = 0; EGLDisplay d = eglGetPlatformDisplay(EGL_PLATFORM_SURFACELESS_MESA, EGL_DEFAULT_DISPLAY, 0); EGLint n; EGLConfig c; static float v[(A + 1) * (B + 1)][6]; static unsigned short ix[A * B * 6]; static unsigned char px[W * H * 4];
	EGLint ca[] = { EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT, EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RED_SIZE, 8, EGL_DEPTH_SIZE, 16, EGL_NONE }, xa[] = { EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE }, pa[] = { EGL_WIDTH, W, EGL_HEIGHT, H, EGL_NONE };
	eglInitialize(d, 0, 0); eglBindAPI(EGL_OPENGL_ES_API); if (!eglChooseConfig(d, ca, &c, 1, &n) || !n) return 1; EGLContext x = eglCreateContext(d, c, 0, xa); EGLSurface s = eglCreatePbufferSurface(d, c, pa); if (!eglMakeCurrent(d, s, s, x)) return 1;
	for (int a = 0; a <= A; a++) for (int b = 0; b <= B; b++) { float *q = v[a * (B + 1) + b], t = 6.2831853f * a / A, u = 6.2831853f * b / B, r = .75f + .35f * cosf(u), nx = cosf(u) * cosf(t), ny = cosf(u) * sinf(t), nz = sinf(u), X = r * cosf(t), Y = r * sinf(t), Z = .35f * sinf(u); const float C = .8f, S = .6f;
		q[0] = X; q[1] = Y * C - Z * S; q[2] = Y * S + Z * C; q[3] = nx; q[4] = ny * C - nz * S; q[5] = ny * S + nz * C; }
	for (int a = 0; a < A; a++) for (int b = 0; b < B; b++) { int o = a * (B + 1) + b, w = o + B + 1; unsigned short t[6] = { o, w, o + 1, o + 1, w, w + 1 }; for (int j = 0; j < 6; j++) ix[i++] = t[j]; }
	GLuint p = glCreateProgram(); glAttachShader(p, sh(GL_VERTEX_SHADER, k == 3 ? VW : VS)); glAttachShader(p, sh(GL_FRAGMENT_SHADER, FS[k])); glBindAttribLocation(p, 0, "pos"); glBindAttribLocation(p, 1, "nor"); glLinkProgram(p); glUseProgram(p);
	glViewport(0, 0, W, H); glClearColor(.1f, .2f, .3f, 1); glEnable(GL_DEPTH_TEST); glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT); glVertexAttribPointer(0, 3, GL_FLOAT, 0, 24, v); glVertexAttribPointer(1, 3, GL_FLOAT, 0, 24, v[0] + 3); glEnableVertexAttribArray(0); glEnableVertexAttribArray(1);
	glDrawElements(GL_TRIANGLES, i, GL_UNSIGNED_SHORT, ix); glReadPixels(0, 0, W, H, GL_RGBA, GL_UNSIGNED_BYTE, px); FILE *f = fopen(argv[2], "wb"); fprintf(f, "P6\n%d %d\n255\n", W, H); for (int y = H - 1; y >= 0; y--) for (int q = 0; q < W; q++) fwrite(px + 4 * (y * W + q), 1, 3, f); fclose(f); printf("%s error %x\n", glGetString(GL_RENDERER), glGetError()); return 0;
}
