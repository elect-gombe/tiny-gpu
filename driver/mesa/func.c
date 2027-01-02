/* SPDX-License-Identifier: MIT */
/* func [OUT.ppm]: the functions of GLSL along a row each, 640 numbers, beside the C library's: the worst difference in steps of 1 / 255. 8 bits stay after the 5 or 6 of the picture, so 5 .. 9 are right.
 * The row "sin far" has more than 2048 turns, where the 138K's unit has only sin = 0: the GPU's floats have 17 digits, so a tenth of a turn is right there, but not one colour for all of it */
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES2/gl2.h>
#include <math.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
enum { W = 640, N = 14, H = 16 * N };
static double inv(double x) { return 1 / sqrt(x); }
static double at(double x) { return atan(x); }
static double p22(double x) { return pow(x, 2.2); }
static const struct { const char *name, *glsl; double (*f)(double); double a, b, mul, add; } R[N] = {      /* x = a + b * column; colour = f(x) * mul + add */
	{ "sin", "sin(x)", sin, -10, .03125, .5, .5 }, { "cos", "cos(x)", cos, -10, .03125, .5, .5 }, { "sin 100 turns", "sin(x)", sin, 0, 1, .5, .5 }, { "sin far", "sin(x)", sin, 12900, 2, .5, .5 }, { "cos far", "cos(x)", cos, -30000, -2, .5, .5 },
	{ "exp2", "exp2(x)", exp2, -8, .0125, 1, 0 }, { "exp2 big", "exp2(x)", exp2, 1, .01171875, .005, 0 }, { "log2", "log2(x)", log2, .5, 1, .1, .1 }, { "log2 small", "log2(x)", log2, .0009765625, .0009765625, .1, 1 }, { "sqrt", "sqrt(x)", sqrt, 0, .0015625, 1, 0 },
	{ "inversesqrt", "inversesqrt(x)", inv, 1, .125, 1, 0 }, { "pow 2.2", "pow(x, 2.2)", p22, 0, .0015625, 1, 0 }, { "exp", "exp(x)", exp, -5, .0078125, 1, 0 }, { "atan", "atan(x)", at, -10, .03125, .3, .5 } };
static GLuint sh(GLenum t, const char *s) { GLuint o = glCreateShader(t); GLint ok; char l[4000]; glShaderSource(o, 1, &s, 0); glCompileShader(o); glGetShaderiv(o, GL_COMPILE_STATUS, &ok); if (!ok) { glGetShaderInfoLog(o, 4000, 0, l); puts(l); exit(1); } return o; }
int main(int argc, char **argv)
{
	EGLDisplay d = eglGetPlatformDisplay(EGL_PLATFORM_SURFACELESS_MESA, EGL_DEFAULT_DISPLAY, 0); EGLint n; EGLConfig c; static unsigned char px[W * H * 4]; static const float v[] = { -1, -1, 1, -1, -1, 1, 1, 1 }; char t[1000]; int bad = 0;
	EGLint ca[] = { EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT, EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RED_SIZE, 8, EGL_NONE }, xa[] = { EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE }, pa[] = { EGL_WIDTH, W, EGL_HEIGHT, H, EGL_NONE };
	eglInitialize(d, 0, 0); eglBindAPI(EGL_OPENGL_ES_API); if (!eglChooseConfig(d, ca, &c, 1, &n) || !n) return 1; EGLContext x = eglCreateContext(d, c, 0, xa); EGLSurface s = eglCreatePbufferSurface(d, c, pa); if (!eglMakeCurrent(d, s, s, x)) return 1;
	GLuint vs = sh(GL_VERTEX_SHADER, "attribute vec2 p; varying float q; void main() { q = p.x * 320.0 + 320.0; gl_Position = vec4(p, 0.0, 1.0); }"); glViewport(0, 0, W, H); glVertexAttribPointer(0, 2, GL_FLOAT, 0, 0, v); glEnableVertexAttribArray(0); glEnable(GL_SCISSOR_TEST);
	for (int k = 0; k < N; k++) {
		snprintf(t, sizeof t, "precision highp float; varying float q; void main() { float x = floor(q) * %.9f + %.9f; gl_FragColor = vec4(vec3(%s * %.9f + %.9f), 1.0); }", R[k].b, R[k].a, R[k].glsl, R[k].mul, R[k].add);
		GLuint p = glCreateProgram(); glAttachShader(p, vs); glAttachShader(p, sh(GL_FRAGMENT_SHADER, t)); glBindAttribLocation(p, 0, "p"); glLinkProgram(p); glUseProgram(p); glScissor(0, 16 * k, W, 16); glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
	}
	glReadPixels(0, 0, W, H, GL_RGBA, GL_UNSIGNED_BYTE, px);
	for (int k = 0; k < N; k++) {
		double most = 0, sum = 0; int where = 0, lo = 255, hi = 0; for (int q = 0; q < W; q++) { const double X = R[k].a + R[k].b * q, y = fmin(1, fmax(0, R[k].f(X) * R[k].mul + R[k].add)) * 255; const int g = px[4 * ((16 * k + 8) * W + q) + 1]; const double e = fabs(g - y); sum += e; if (e > most) most = e, where = q; if (g < lo) lo = g; if (g > hi) hi = g; }
		const bool far = strstr(R[k].name, "far"), ok = far ? hi - lo > 200 && sum / W < 30 : most < 9; bad += !ok; printf("%-14s worst %5.1f at x = %-11g mean %5.2f colours %d..%d%s\n", R[k].name, most, R[k].a + R[k].b * where, sum / W, lo, hi, ok ? "" : "  WRONG");
	}
	if (argc > 1) { FILE *f = fopen(argv[1], "wb"); fprintf(f, "P6\n%d %d\n255\n", W, H); for (int q = 0; q < W * H; q++) fwrite(px + 4 * q, 1, 3, f); fclose(f); }
	printf("%s, error %x, %d wrong\n", glGetString(GL_RENDERER), glGetError(), bad); return bad != 0;
}
