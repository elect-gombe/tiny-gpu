/* SPDX-License-Identifier: MIT */
/* Random rectangles as a browser's compositor draws them, into a buffer of the driver with 16 bits a pixel: rects SEED PICTURES. Each picture is compared with what the CPU works out: a channel may be off by one
 * step, and one more for each see-through layer. What is one colour or texel on pixel the driver takes for tg_2d; with TINYGPU_WHOLE=1 all goes through the shaders.
 * rects 0 FRAMES: the time of a page's picture (6 pieces, 640 x 416). GBM=/dev/dri/.. is needed. */
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES3/gl3.h>
#include <GLES2/gl2ext.h>
#include <fcntl.h>
#include <gbm.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
enum { W = 640, H = 416, T = 5 };
static const int tw[T] = { 512, 126, 64, 21, 200 }, th[T] = { 256, 512, 64, 414, 100 };
static unsigned r; static unsigned rnd(unsigned n) { r ^= r << 13; r ^= r >> 17; r ^= r << 5; return r % n; }
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e3 + t.tv_nsec * 1e-6; }
static GLuint sh(GLuint p, GLenum t, const char *s) { GLuint o = glCreateShader(t); GLint ok; glShaderSource(o, 1, &s, 0); glCompileShader(o); glGetShaderiv(o, GL_COMPILE_STATUS, &ok); if (!ok) exit((puts("shader"), 1)); glAttachShader(p, o); return o; }
static GLuint prog(const char *f) { GLuint p = glCreateProgram(); sh(p, GL_VERTEX_SHADER, "attribute vec4 a; uniform mat4 mv, pr, ts; varying vec2 t; void main() { t = (ts * vec4(a.xy, 0., 1.)).xy; gl_Position = pr * (mv * vec4(a.xy, 0., 1.)); }"); sh(p, GL_FRAGMENT_SHADER, f); glBindAttribLocation(p, 0, "a"); glLinkProgram(p); return p; }
static GLuint P[4]; static GLuint tex[T]; static unsigned char *cp[T];
/* what must be there: worked out by the CPU, in the 5, 6 and 5 bits that the buffer has (P[3] multiplies what the filter cut off: one step more for it). may[]: a scaled rectangle was here, or how many see-through layers lie on it */
static unsigned char ref[W * H][3], may[W * H]; static const int top[3] = { 31, 63, 31 }; static int cut[5];
static void plot(int k, int t, int x, int y, int w, int h, int flip, float alpha, const float *c, int bl, int swap)
{
	for (int j = y < 0 ? 0 : y; j < y + h && j < H; j++) for (int i = x < 0 ? 0 : x; i < x + w && i < W; i++) {
		if (cut[4] && (i < cut[0] || j < cut[1] || i >= cut[0] + cut[2] || j >= cut[1] + cut[3])) continue;
		int at = j * W + i; float q[4]; if (w != tw[t] && k != 2) { may[at] = 255; continue; }
		if (k == 2) memcpy(q, c, 16); else { const unsigned char *s = cp[t] + 4 * ((flip ? h - 1 - (j - y) : j - y) * w + i - x); for (int m = 0; m < 4; m++) q[m] = s[m] / 255.f; if (k == 3) { float a = q[0]; for (int m = 0; m < 3; m++) q[m] *= a; } else { if (swap) { float a = q[0]; q[0] = q[2]; q[2] = a; } for (int m = 0; m < 4; m++) q[m] *= k ? alpha : 1; } }
		if (!bl) may[at] = k == 3; else if (may[at] < 250) may[at]++;
		for (int m = 0; m < 3; m++) { float v = q[m] + (bl ? ref[at][m] / (float)top[m] * (1 - q[3]) : 0); ref[at][m] = (v > 1 ? 1 : v) * top[m] + .5f; }
	}
}
static void blank(float r, float g, float b) { float c[3] = { r, g, b }; for (int i = 0; i < W * H; i++) { may[i] = 0; for (int m = 0; m < 3; m++) ref[i][m] = c[m] * top[m] + .5f; } glClearColor(r, g, b, 1); glClear(GL_COLOR_BUFFER_BIT); }
static void mat(GLuint p, const char *n, float sx, float sy, float x, float y) { float m[16] = { sx, 0, 0, 0, 0, sy, 0, 0, 0, 0, 1, 0, x, y, 0, 1 }; glUniformMatrix4fv(glGetUniformLocation(p, n), 1, GL_FALSE, m); }
static int swp;
static void rect(int k, int t, float x, float y, float w, float h, int flip, float alpha, const float *c)
{
	static const float v[8] = { 0, 0, 1, 0, 1, 1, 0, 1 }; GLuint p = P[k];
	glUseProgram(p); mat(p, "mv", w, h, x, y); mat(p, "pr", 2.f / W, 2.f / H, -1, -1); mat(p, "ts", 1, flip ? -1 : 1, 0, flip ? 1 : 0); { int sw = swp = r >> 7 & 1; float m[16] = { !sw, 0, sw, 0, 0, 1, 0, 0, sw, 0, !sw, 0, 0, 0, 0, 1 }; glUniformMatrix4fv(glGetUniformLocation(p, "cs"), 1, GL_FALSE, m); } glUniform1f(glGetUniformLocation(p, "op"), alpha); if (c) glUniform4fv(glGetUniformLocation(p, "col"), 1, c);
	glBindTexture(GL_TEXTURE_2D, tex[t]); glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 0, v); glEnableVertexAttribArray(0); glDrawArrays(GL_TRIANGLE_FAN, 0, 4);
}
int main(int argc, char **argv)
{
	int seed = atoi(argv[1]), n = atoi(argv[2]), bad = 0, most = 0; long off = 0, seen = 1; static unsigned char up[512 * 512 * 4], got[W * H * 4 + 4]; r = seed * 2654435761u + 1;
	struct gbm_device *g = gbm_create_device(open(getenv("GBM"), O_RDWR)); EGLDisplay d = eglGetPlatformDisplay(EGL_PLATFORM_GBM_KHR, g, 0); eglInitialize(d, 0, 0); eglBindAPI(EGL_OPENGL_ES_API);
	EGLConfig cf; EGLint nc; eglChooseConfig(d, (EGLint[]){ EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT, EGL_SURFACE_TYPE, EGL_WINDOW_BIT, EGL_NONE }, &cf, 1, &nc); EGLContext c = eglCreateContext(d, cf, 0, (EGLint[]){ EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE }); if (!eglMakeCurrent(d, 0, 0, c)) return puts("no context"), 1;
	struct gbm_bo *b = gbm_bo_create(g, 1024, H, GBM_FORMAT_RGB565, GBM_BO_USE_RENDERING | GBM_BO_USE_LINEAR); if (!b) return puts("no buffer"), 1; int fd = gbm_bo_get_fd(b);
	EGLImage im = eglCreateImage(d, EGL_NO_CONTEXT, EGL_LINUX_DMA_BUF_EXT, 0, (EGLAttrib[]){ EGL_WIDTH, W, EGL_HEIGHT, H, EGL_LINUX_DRM_FOURCC_EXT, GBM_FORMAT_RGB565, EGL_DMA_BUF_PLANE0_FD_EXT, fd, EGL_DMA_BUF_PLANE0_OFFSET_EXT, 0, EGL_DMA_BUF_PLANE0_PITCH_EXT, gbm_bo_get_stride(b), EGL_NONE }); if (!im) return puts("no image"), 1;
	GLuint ft, fb; glGenTextures(1, &ft); glBindTexture(GL_TEXTURE_2D, ft); ((PFNGLEGLIMAGETARGETTEXTURE2DOESPROC)eglGetProcAddress("glEGLImageTargetTexture2DOES"))(GL_TEXTURE_2D, im); glGenFramebuffers(1, &fb); glBindFramebuffer(GL_FRAMEBUFFER, fb); glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, ft, 0); if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) return puts("no frame"), 1;
	glViewport(0, 0, W, H); glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
#define HEAD "precision mediump float; varying vec2 t; uniform sampler2D s; uniform mat4 cs; uniform float op; uniform vec4 col; void main() { "
	P[0] = prog(HEAD "gl_FragColor = cs * texture2D(s, t); }"); P[1] = prog(HEAD "gl_FragColor = (cs * texture2D(s, t)) * op; }"); P[2] = prog(HEAD "gl_FragColor = col; }"); P[3] = prog(HEAD "vec4 c = texture2D(s, t); gl_FragColor = vec4(c.rgb * c.r, 1.); }");
	glGenTextures(T, tex);
	for (int k = 0; k < T; k++) {
		glBindTexture(GL_TEXTURE_2D, tex[k]); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, k == 4 ? GL_NEAREST : GL_LINEAR); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, k == 4 ? GL_NEAREST : GL_LINEAR); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
		for (int i = 0; i < tw[k] * th[k]; i++) { int a = k == 3 || k == 2 ? rnd(256) : 255; for (int j = 0; j < 3; j++) up[4 * i + j] = (i / tw[k] * (3 + j) + i % tw[k] * (5 - j) + rnd(40)) % 256 * a / 255; up[4 * i + 3] = a; }
		cp[k] = malloc(4 * tw[k] * th[k]); memcpy(cp[k], up, 4 * tw[k] * th[k]); glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, tw[k], th[k], 0, GL_RGBA, GL_UNSIGNED_BYTE, up);
	}
	if (!seed) {
		double a = 0, most = 0; for (int k = 0; k < n + 2; k++) { double t = now(); int y = k % 200; for (int j = 0; j < 3; j++) { rect(0, 0, 0, j * 256 - y, 512, 256, 0, 1, 0); rect(0, 1, 512, j * 512 - y, 126, 512, 0, 1, 0); } glEnable(GL_BLEND); glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA); rect(0, 3, 617, 0, 21, 414, 0, 1, 0); glDisable(GL_BLEND); glFinish(); t = now() - t; if (k > 1) a += t, most = t > most ? t : most; }
		printf("rects: a page's picture %.1f ms, %.1f at most\n", a / n, most); return 0;
	}
	for (int k = 0; k < n; k++) {
		if (getenv("SAY")) fprintf(stderr, "== picture %d\n", k);
		int m = 1 + rnd(9), wrong = 0; if (!k || rnd(4)) { float c[3]; for (int j = 0; j < 3; j++) c[j] = rnd(9) / 8.f; blank(c[0], c[1], c[2]); }
		for (int i = 0; i < m; i++) {
			int t = rnd(T), kind = rnd(12) ? rnd(3) : 3, bl = kind != 3 && rnd(2), flip = !rnd(6); float x = (int)rnd(W + 100) - 100, y = (int)rnd(H + 100) - 100, w = tw[t], h = th[t], c[4]; c[3] = bl ? rnd(256) / 255.f : 1; for (int j = 0; j < 3; j++) c[j] = rnd(256) / 255.f * c[3];
			if (kind == 2) w = 1 + rnd(300), h = 1 + rnd(200); else if (!rnd(12)) w *= 1.5f, h *= 1.25f;
			if (rnd(3) == 0) glEnable(GL_SCISSOR_TEST), cut[0] = rnd(W / 2), cut[1] = rnd(H / 2), cut[2] = 1 + rnd(W / 2), cut[3] = 1 + rnd(H / 2), cut[4] = 1, glScissor(cut[0], cut[1], cut[2], cut[3]); else cut[4] = 0, glDisable(GL_SCISSOR_TEST);
			if (bl) glEnable(GL_BLEND), glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA); else glDisable(GL_BLEND);
			{ float al = kind == 1 && bl ? rnd(256) / 255.f : 1; rect(kind, t, x, y, w, h, flip, al, c); plot(kind, t, x, y, w, h, flip, al, c, bl, swp); }
			if (!rnd(8)) { static unsigned char z[16 * 16 * 4]; int a = t == 2 || t == 3 ? 128 : 255; for (int j = 0; j < 1024; j++) z[j] = j % 4 == 3 ? a : rnd(a + 1); int zx = rnd(tw[t] - 16), zy = rnd(th[t] - 16); for (int j = 0; j < 16; j++) memcpy(cp[t] + 4 * ((zy + j) * tw[t] + zx), z + 64 * j, 64); glBindTexture(GL_TEXTURE_2D, tex[t]); glTexSubImage2D(GL_TEXTURE_2D, 0, zx, zy, 16, 16, GL_RGBA, GL_UNSIGNED_BYTE, z); }
			if (!rnd(10)) glFlush();
		}
		glDisable(GL_SCISSOR_TEST); glReadPixels(0, 0, W, H, GL_RGBA, GL_UNSIGNED_BYTE, got); for (int i = 0; i < W * H; i++) if (may[i] < 250) for (int j = 0; j < 3; j++) { int v = got[4 * i + j] >> (j == 1 ? 2 : 3), d = abs(v - ref[i][j]); off += !!d; most = d > most ? d : most; seen++; if (d > 1 + may[i] && !wrong++) printf("seed %d, picture %d: %d,%d channel %d: %d, not %d (%d layers)\n", seed, k, i % W, i / W, j, v, ref[i][j], may[i]); }
		bad += !!wrong; if (rnd(2)) blank(0, 0, 0);
	}
	printf("rects: seed %d, %d pictures, %d wrong; %.3f %% of the channels off by a step, %d at most; error %x\n", seed, n, bad, 100. * off / seen, most, glGetError()); return !!bad;
}
