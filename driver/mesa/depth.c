/* SPDX-License-Identifier: MIT */
/* depth OUT.ppm [SEED [PROGRAMS [g][f][s][n]]]: things of different programs that go through each other, with a depth test; for a picture by the CPU and one by the GPU to compare. Bars through the whole picture, each with its own slope in depth, so that
 * each crosses all others; the programs in turn, the first two bars without a depth test (as a background). g: some of them are blended, s: all with the same constants (one pass a program), n: the programs look at the pixels beside theirs, f: every seventh bar has no depth test; both need depths that the circuit has forgotten by then, so those pictures are wrong in places (tg_stats.lost_depth). FRAMES=n: so many times, prints the shortest time */
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES2/gl2.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
static GLuint sh(GLenum t, const char *s) { GLuint o = glCreateShader(t); GLint ok; char l[4000]; glShaderSource(o, 1, &s, 0); glCompileShader(o); glGetShaderiv(o, GL_COMPILE_STATUS, &ok); if (!ok) { glGetShaderInfoLog(o, 4000, 0, l); puts(l); exit(1); } return o; }
static unsigned r; static float rnd(void) { r = r * 1664525u + 1013904223u; return (r >> 8) / 16777216.f; }
int main(int argc, char **argv)
{
	const int W = 640, H = 480, np = argc > 3 ? atoi(argv[3]) : 6, glass = argc > 4 && strchr(argv[4], 'g'), near = argc > 4 && strchr(argv[4], 'n'), same = argc > 4 && strchr(argv[4], 's'), loose = argc > 4 && strchr(argv[4], 'f'); EGLDisplay d = eglGetPlatformDisplay(EGL_PLATFORM_SURFACELESS_MESA, EGL_DEFAULT_DISPLAY, 0); EGLint n; EGLConfig c; static unsigned char px[640 * 480 * 4]; char t[1000]; GLuint p[64]; int calls = 0;
	EGLint ca[] = { EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT, EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RED_SIZE, 8, EGL_DEPTH_SIZE, 16, EGL_NONE }, xa[] = { EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE }, pa[] = { EGL_WIDTH, W, EGL_HEIGHT, H, EGL_NONE };
	eglInitialize(d, 0, 0); eglBindAPI(EGL_OPENGL_ES_API); if (!eglChooseConfig(d, ca, &c, 1, &n) || !n) return 1; EGLContext x = eglCreateContext(d, c, 0, xa); EGLSurface s = eglCreatePbufferSurface(d, c, pa); if (!eglMakeCurrent(d, s, s, x)) return 1;
	r = (argc > 2 ? atoi(argv[2]) : 0) * 2654435761u + 7; GLuint vs = sh(GL_VERTEX_SHADER, "attribute vec4 p; attribute vec2 u; varying vec2 v; void main() { gl_Position = p; v = u; }");
	for (int k = 0; k < np; k++) {                          /* another number in the text: another program */
		snprintf(t, sizeof t, "%sprecision highp float; varying vec2 v; uniform vec4 q; void main() { float g = step(0.5, fract(v.x * %d.0) + %s); gl_FragColor = vec4(mix(q.rgb, vec3(%.3f, %.3f, %.3f), g), q.a); }", near ? "#extension GL_OES_standard_derivatives : enable\n" : "", 3 + k, near ? "step(1e6, fwidth(v.x))" : "0.0", (k * 5 % 8) / 8., (k * 3 % 8) / 8., (k % 8) / 8.);
		p[k] = glCreateProgram(); glAttachShader(p[k], vs); glAttachShader(p[k], sh(GL_FRAGMENT_SHADER, t)); glBindAttribLocation(p[k], 0, "p"); glBindAttribLocation(p[k], 1, "u"); glLinkProgram(p[k]);
	}
	glViewport(0, 0, W, H); glEnableVertexAttribArray(0); glEnableVertexAttribArray(1); glDepthFunc(GL_LESS); glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
	const unsigned r0 = r; const int times = getenv("FRAMES") ? atoi(getenv("FRAMES")) : 1; double best = 1e9;
	for (int q = 0; q < times; q++) { struct timespec a, b; clock_gettime(CLOCK_MONOTONIC, &a); r = r0; calls = 0;
	for (int f = 0; f < 2; f++) {                           /* two pictures, the second over the first one without a clear of the colours */
		glClearColor(.1f, .2f, .3f, 1); glClear(f ? GL_DEPTH_BUFFER_BIT : GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);
		for (int k = 0, m = f ? 8 : 24; k < m; k++) {
			float a = rnd() * 6.283f, w = .03f + .09f * rnd(), ox = f ? rnd() * .6f - .3f : 0, oy = f ? rnd() * .6f - .3f : 0, l = f ? .3f : 1.3f, X = cosf(a), Y = sinf(a), z0 = rnd() * 1.6f - .8f, z1 = rnd() * 1.6f - .8f; int free_ = loose ? k % 7 == 6 : k < 2, gl = glass && k % 5 == 3;
			float v[] = { ox - l * X - w * Y, oy - l * Y + w * X, z0, 0, 0, ox - l * X + w * Y, oy - l * Y - w * X, z0, 0, 1, ox + l * X - w * Y, oy + l * Y + w * X, z1, 1, 0, ox + l * X + w * Y, oy + l * Y - w * X, z1, 1, 1 }; GLuint q = p[k % np];
			glUseProgram(q); float e[3] = { rnd(), rnd(), rnd() }; if (same) e[0] = e[1] = e[2] = .9f; glUniform4f(glGetUniformLocation(q, "q"), e[0], e[1], e[2], gl ? .5f : 1); if (free_) glDisable(GL_DEPTH_TEST); else glEnable(GL_DEPTH_TEST); if (gl) glEnable(GL_BLEND); else glDisable(GL_BLEND);
			glVertexAttribPointer(0, 3, GL_FLOAT, 0, 20, v); glVertexAttribPointer(1, 2, GL_FLOAT, 0, 20, v + 3); glDrawArrays(GL_TRIANGLE_STRIP, 0, 4); calls++;
		}
		glReadPixels(0, 0, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, px);
	}
	clock_gettime(CLOCK_MONOTONIC, &b); double ms = (b.tv_sec - a.tv_sec) * 1e3 + (b.tv_nsec - a.tv_nsec) / 1e6; best = ms < best ? ms : best; }
	glReadPixels(0, 0, W, H, GL_RGBA, GL_UNSIGNED_BYTE, px); FILE *o = fopen(argv[1], "wb"); fprintf(o, "P6\n%d %d\n255\n", W, H); for (int y = H - 1; y >= 0; y--) for (int q = 0; q < W; q++) fwrite(px + 4 * (y * W + q), 1, 3, o); fclose(o);
	printf("%s, %d draw calls, at best %.1f ms, error %x\n", glGetString(GL_RENDERER), calls, best, glGetError()); return 0;
}
