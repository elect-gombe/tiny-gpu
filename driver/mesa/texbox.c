/* SPDX-License-Identifier: MIT */
/* Writes to textures, whole and in boxes, between draw calls that use them: texbox SEED STEPS. What is drawn is compared with what the CPU knows must be there. texbox 0 FRAMES: the time of a small write to a big atlas (one byte a texel, 2048 x 2048) and a draw call with it, as a browser's scroll bar does. texbox -1 FRAMES: see there.
 * texbox SEED STEPS more: two textures more (blue in the lowest byte; with levels), and what else happens to pictures that are drawn and then used: parts of one drawn into another, blended too, read back, copied, cleared, made new, changed by a compute shader.
 * With -DGBM and GBM=/dev/dri/..: the picture is a buffer of the driver, 16 bits a pixel, as a compositor has them: the GPU draws straight into it, and its work waits in the queue while the textures change. */
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES3/gl31.h>
#include <GLES2/gl2ext.h>
#ifdef GBM
#include <fcntl.h>
#include <gbm.h>
#endif
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#ifndef SIZE
#define SIZE 256		/* 600: the picture is more than one of the GPU's frames wide; 250: rows that do not end at round addresses */
#endif
enum { N = SIZE, T = 6 };
static unsigned char tex[T][N][N][4], want[2 * N][2 * N][4], got[2 * N][2 * N][4], up[N * N * 4]; static int soft[T], images; static unsigned r = 1; static unsigned rnd(unsigned n) { r ^= r << 13; r ^= r >> 17; r ^= r << 5; return r % n; }
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e3 + t.tv_nsec * 1e-6; }
static GLuint sh(GLenum t, const char *s) { GLuint o = glCreateShader(t); GLint ok; glShaderSource(o, 1, &s, 0); glCompileShader(o); glGetShaderiv(o, GL_COMPILE_STATUS, &ok); if (!ok) exit((puts("shader"), 1)); return o; }
static void square(int c)
{
	static float v[16]; float x = c % 2 - 1, y = c / 2 - 1, q[16] = { x, y, 0, 0, x + 1, y, 1, 0, x, y + 1, 0, 1, x + 1, y + 1, 1, 1 }; memcpy(v, q, sizeof v);
	glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 16, v); glVertexAttribPointer(1, 2, GL_FLOAT, GL_FALSE, 16, v + 2); glEnableVertexAttribArray(0); glEnableVertexAttribArray(1); glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
}
int main(int argc, char **argv)
{
	int seed = argc > 1 ? atoi(argv[1]) : 1, steps = argc > 2 ? atoi(argv[2]) : 300, bad = 0, reads = 0, draws = 0; int near = 1; EGLDisplay d;
#ifdef GBM
	struct gbm_device *g = getenv("GBM") ? gbm_create_device(open(getenv("GBM"), O_RDWR)) : NULL; if (g) d = eglGetPlatformDisplay(EGL_PLATFORM_GBM_KHR, g, 0); else
#endif
		d = eglGetPlatformDisplay(EGL_PLATFORM_SURFACELESS_MESA, EGL_DEFAULT_DISPLAY, 0);
	EGLint n; EGLConfig c; EGLContext x;
	EGLint ca[] = { EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT, EGL_SURFACE_TYPE, 0, EGL_NONE }, xa[] = { EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE };
	if (!eglInitialize(d, 0, 0) || !eglBindAPI(EGL_OPENGL_ES_API) || !eglChooseConfig(d, ca, &c, 1, &n) || !n || !(x = eglCreateContext(d, c, 0, xa)) || !eglMakeCurrent(d, EGL_NO_SURFACE, EGL_NO_SURFACE, x)) exit((printf("EGL %x\n", eglGetError()), 1));
	GLuint p = glCreateProgram(), t[T], f[T], out, fbo; glAttachShader(p, sh(GL_VERTEX_SHADER, "attribute vec4 pos; attribute vec2 col; varying vec2 uv; void main() { gl_Position = pos; uv = col; }")); glAttachShader(p, sh(GL_FRAGMENT_SHADER, "precision highp float; varying vec2 uv; uniform sampler2D t; void main() { gl_FragColor = texture2D(t, uv); }"));
	glBindAttribLocation(p, 0, "pos"); glBindAttribLocation(p, 1, "col"); glLinkProgram(p); glUseProgram(p); glPixelStorei(GL_UNPACK_ALIGNMENT, 1); glDisable(GL_DITHER);
	glGenTextures(1, &out); glBindTexture(GL_TEXTURE_2D, out); glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, 2 * N, 2 * N, 0, GL_RGBA, GL_UNSIGNED_BYTE, 0); 
#ifdef GBM
	if (g) {
		struct gbm_bo *b = gbm_bo_create(g, 1024, 2 * N, GBM_FORMAT_RGB565, GBM_BO_USE_RENDERING | GBM_BO_USE_LINEAR); if (!b) exit((puts("no buffer"), 1)); printf("a buffer with %u bytes a row\n", gbm_bo_get_stride(b)); near = 8;       /* (1024: rows of 2048 bytes, as the GPU wants them, from any driver) */
		const EGLint at[] = { EGL_WIDTH, 2 * N, EGL_HEIGHT, 2 * N, EGL_LINUX_DRM_FOURCC_EXT, GBM_FORMAT_RGB565, EGL_DMA_BUF_PLANE0_FD_EXT, gbm_bo_get_fd(b), EGL_DMA_BUF_PLANE0_OFFSET_EXT, 0, EGL_DMA_BUF_PLANE0_PITCH_EXT, gbm_bo_get_stride(b), EGL_NONE };
		((PFNGLEGLIMAGETARGETTEXTURE2DOESPROC)eglGetProcAddress("glEGLImageTargetTexture2DOES"))(GL_TEXTURE_2D, ((PFNEGLCREATEIMAGEKHRPROC)eglGetProcAddress("eglCreateImageKHR"))(d, EGL_NO_CONTEXT, EGL_LINUX_DMA_BUF_EXT, NULL, at)); if (glGetError()) exit((puts("no image"), 1));
	}
#endif
	glGenFramebuffers(1, &fbo); glBindFramebuffer(GL_FRAMEBUFFER, fbo); glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, out, 0);
	glViewport(0, 0, 2 * N, 2 * N); glClearColor(0, 0, 0, 0); glClear(GL_COLOR_BUFFER_BIT); glGenTextures(T, t); glGenFramebuffers(T, f); printf("%s\n", glGetString(GL_RENDERER));
	if (!seed) {
		static unsigned char big[2048 * 2048]; memset(big, 7, sizeof big); glBindTexture(GL_TEXTURE_2D, t[0]); glTexImage2D(GL_TEXTURE_2D, 0, GL_R8, 2048, 2048, 0, GL_RED, GL_UNSIGNED_BYTE, argc > 3 ? big : 0); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
		for (int k = 0; k < steps; k++) { double a = now(); glTexSubImage2D(GL_TEXTURE_2D, 0, k % 20 * 16, 40, 13, 90, GL_RED, GL_UNSIGNED_BYTE, big); square(k % 4); glFinish(); printf("%.1f ", now() - a); } puts("ms"); return glGetError();
	}
	if (seed < 0) {			/* -1 FRAMES: a new colour, a square with it, and on at once: the GPU is behind */
		static const unsigned char cl[8] = { 0, 40, 80, 120, 160, 200, 240, 255 }; glBindTexture(GL_TEXTURE_2D, t[0]); memset(up, 0, sizeof up); glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, N, N, 0, GL_RGBA, GL_UNSIGNED_BYTE, up); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
		for (int k = 0; k < steps; k++) { double a = now(); memset(up, cl[k % 8], sizeof up); glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, N, N / 2 + k % 4, GL_RGBA, GL_UNSIGNED_BYTE, up); square(k % 4); glFlush(); printf("%.1f ", now() - a);
			if (k % 4 == 3) { glReadPixels(0, 0, 2 * N, 2 * N, GL_RGBA, GL_UNSIGNED_BYTE, got); for (int j = 0; j < 4; j++) { int g = got[j / 2 * N + 60][j % 2 * N + 60][0], q = cl[(k - 3 + j) % 8]; if (abs(g - q) > 8) { printf("(square %d: %d, not %d) ", j, g, q); bad++; } } } }
		printf("ms, %d squares wrong\n", bad); return bad != 0;
	}
	const int more = argc > 3, nt = more ? T : 4; r = seed * 7919;
	for (int k = 0; k < nt; k++) {		/* 0, 1: four bytes; 2: one byte; 3: four bytes, never filled as a whole; 4: blue first; 5: with levels */
		glBindTexture(GL_TEXTURE_2D, t[k]); for (int i = 0; i < N * N * 4; i++) up[i] = rnd(256); if (k == 2) glTexImage2D(GL_TEXTURE_2D, 0, GL_R8, N, N, 0, GL_RED, GL_UNSIGNED_BYTE, up); else if (k == 4) glTexImage2D(GL_TEXTURE_2D, 0, GL_BGRA_EXT, N, N, 0, GL_BGRA_EXT, GL_UNSIGNED_BYTE, up); else if (k == 5) { glTexStorage2D(GL_TEXTURE_2D, 4, GL_RGBA8, N, N); glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, N, N, GL_RGBA, GL_UNSIGNED_BYTE, up); } else glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, N, N, 0, GL_RGBA, GL_UNSIGNED_BYTE, k == 3 ? 0 : up);
		for (int i = 0; i < N * N; i++) for (int j = 0; j < 4; j++) tex[k][i / N][i % N][j] = k == 2 ? j ? j == 3 ? 255 : 0 : up[i] : k == 3 ? 0 : up[4 * i + (k == 4 && j < 3 ? 2 - j : j)];
		glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
		if (k != 2) { glBindFramebuffer(GL_FRAMEBUFFER, f[k]); glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, t[k], 0); if (k == 3) glReadPixels(0, 0, N, N, GL_RGBA, GL_UNSIGNED_BYTE, tex[k]); glBindFramebuffer(GL_FRAMEBUFFER, fbo); }		/* (3: what it starts with is anybody's guess) */
	}
	for (int k = 0; k < steps; k++) {
		int q = rnd(nt), op = rnd(more ? 28 : 16), w = 1 + rnd(rnd(4) ? 24 : N), h = 1 + rnd(rnd(4) ? 24 : N), x0 = rnd(N - w + 1), y0 = rnd(N - h + 1); glBindTexture(GL_TEXTURE_2D, t[q]);
		if (op < 7) {
			int b = q == 2 ? 1 : 4; for (int i = 0; i < w * h * b; i++) up[i] = rnd(256);
			glTexSubImage2D(GL_TEXTURE_2D, 0, x0, y0, w, h, q == 2 ? GL_RED : q == 4 ? GL_BGRA_EXT : GL_RGBA, GL_UNSIGNED_BYTE, up); for (int i = 0; i < w * h; i++) { unsigned char *o = tex[q][y0 + i / w][x0 + i % w]; memcpy(o, up + b * i, b); if (q == 4) { unsigned char c = o[0]; o[0] = o[2]; o[2] = c; } }
		} else if (op < 13) { int s = rnd(4); square(s); draws++; for (int y = 0; y < N; y++) memcpy(want[y + s / 2 * N][s % 2 * N], tex[q][y], N * 4); }
		else if (op == 13 && q != 2) {	/* cleared by a scissor, as a framebuffer */
			unsigned char v[4] = { rnd(2) * 255, rnd(2) * 255, rnd(2) * 255, 255 }; glBindFramebuffer(GL_FRAMEBUFFER, f[q]); glEnable(GL_SCISSOR_TEST); glScissor(x0, y0, w, h); glClearColor(v[0] / 255., v[1] / 255., v[2] / 255., 1); glClear(GL_COLOR_BUFFER_BIT); glDisable(GL_SCISSOR_TEST); glBindFramebuffer(GL_FRAMEBUFFER, fbo);
			for (int y = 0; y < h; y++) for (int i = 0; i < w; i++) memcpy(tex[q][y0 + y][x0 + i], v, 4);
		} else if (op == 14 && q != 2 && near == 1) {	/* from the picture */
			int a = rnd(2 * N - w), e = rnd(2 * N - h); glCopyTexSubImage2D(GL_TEXTURE_2D, 0, x0, y0, a, e, w, h); for (int y = 0; y < h; y++) memcpy(tex[q][y0 + y][x0], want[e + y][a], 4 * w);
		} else if (op == 15 && q != 2) {	/* one texture drawn into the other */
			int s = rnd(nt); if (s == q) continue; glBindTexture(GL_TEXTURE_2D, t[s]); glBindFramebuffer(GL_FRAMEBUFFER, f[q]); glViewport(0, 0, 2 * N, 2 * N); square(0); glViewport(0, 0, 2 * N, 2 * N); glBindFramebuffer(GL_FRAMEBUFFER, fbo); memcpy(tex[q], tex[s], sizeof tex[q]);
		} else if (op > 15 && op < 20 && q != 2) {	/* a part of one drawn into the other, some of it twice, or over what is there; then often used at once */
			int s = rnd(nt), over = rnd(3) == 0; if (s == q) continue; glBindTexture(GL_TEXTURE_2D, t[s]); glBindFramebuffer(GL_FRAMEBUFFER, f[q]); glEnable(GL_SCISSOR_TEST); if (over) glEnable(GL_BLEND), glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
			for (int n = 1 + rnd(3); n--; x0 = rnd(N - w + 1), y0 = rnd(N - h + 1)) {
				glScissor(x0, y0, w, h); glViewport(0, 0, 2 * N, 2 * N); square(0);
				for (int y = y0; y < y0 + h; y++) for (int i = x0; i < x0 + w; i++) for (int j = 0; j < 4; j++) { int v = tex[s][y][i][j] + (over ? (tex[q][y][i][j] * (255 - tex[s][y][i][3]) + 127) / 255 : 0); soft[q] |= over; tex[q][y][i][j] = v > 255 ? 255 : v; }
			}
			glDisable(GL_SCISSOR_TEST); glDisable(GL_BLEND); glBindFramebuffer(GL_FRAMEBUFFER, fbo);
			if (rnd(2)) { int z = rnd(4); glBindTexture(GL_TEXTURE_2D, t[q]); square(z); draws++; for (int y = 0; y < N; y++) memcpy(want[y + z / 2 * N][z % 2 * N], tex[q][y], N * 4); }
		} else if (op == 20 && q != 2) {	/* read back, a part */
			glBindFramebuffer(GL_FRAMEBUFFER, f[q]); glReadPixels(x0, y0, w, h, GL_RGBA, GL_UNSIGNED_BYTE, up); glBindFramebuffer(GL_FRAMEBUFFER, fbo); int b = 0; for (int i = 0; i < w * h * 4; i++) { unsigned char *o = &tex[q][y0 + i / 4 / w][x0 + i / 4 % w][i % 4]; b += abs(up[i] - *o) > (soft[q] ? 6 : 1); if (soft[q]) *o = up[i]; }
			if (b && !bad++) printf("step %d: %d bytes of texture %d read back wrong\n", k, b, q);
		} else if ((op == 21 || op == 22) && q != 2) {	/* copied without a shader */
			int s = rnd(nt), a = rnd(N - w + 1), e = rnd(N - h + 1); if (s == q || s == 2) continue;
			glBindFramebuffer(GL_READ_FRAMEBUFFER, f[s]); glBindFramebuffer(GL_DRAW_FRAMEBUFFER, f[q]); glBlitFramebuffer(a, e, a + w, e + h, x0, y0, x0 + w, y0 + h, GL_COLOR_BUFFER_BIT, GL_NEAREST); glBindFramebuffer(GL_FRAMEBUFFER, fbo); for (int y = 0; y < h; y++) memcpy(tex[q][y0 + y][x0], tex[s][e + y][a], 4 * w); soft[q] |= soft[s];
		} else if (op == 23 && q != 2) {	/* all of it one colour, and perhaps nothing drawn */
			unsigned char v[4] = { rnd(2) * 255, rnd(2) * 255, rnd(2) * 255, rnd(2) * 255 }; glBindFramebuffer(GL_FRAMEBUFFER, f[q]); glClearColor(v[0] / 255., v[1] / 255., v[2] / 255., v[3] / 255.); glClear(GL_COLOR_BUFFER_BIT); glBindFramebuffer(GL_FRAMEBUFFER, fbo); for (int i = 0; i < N * N; i++) memcpy(tex[q][i / N][i % N], v, 4); soft[q] = 0;
		} else if (op == 24 && q != 2) {	/* all of it new, as a film */
			for (int i = 0; i < N * N * 4; i++) up[i] = rnd(256);
			glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, N, N, q == 4 ? GL_BGRA_EXT : GL_RGBA, GL_UNSIGNED_BYTE, up); for (int i = 0; i < N * N * 4; i++) tex[q][i / 4 / N][i / 4 % N][i % 4] = up[q == 4 && i % 4 < 3 ? i - i % 4 + 2 - i % 4 : i]; soft[q] = 0;
		} else if (op == 27 && q == 5) {	/* its channels change places, as an image of a compute shader */
			static GLuint cs; GLint ok; if (!cs) { const char *c = "#version 310 es\nlayout(local_size_x = 1) in; layout(rgba8, binding = 0) readonly uniform highp image2D a; layout(rgba8, binding = 1) writeonly uniform highp image2D b; layout(location = 0) uniform ivec2 o; void main() { ivec2 p = o + ivec2(gl_GlobalInvocationID.xy); imageStore(b, p, imageLoad(a, p).brga); }"; GLuint z = glCreateShader(GL_COMPUTE_SHADER); glShaderSource(z, 1, &c, 0); glCompileShader(z); cs = glCreateProgram(); glAttachShader(cs, z); glLinkProgram(cs); glGetProgramiv(cs, GL_LINK_STATUS, &ok); if (!ok) exit((puts("compute shader"), 1)); }
			GLint was; glGetIntegerv(GL_CURRENT_PROGRAM, &was); glUseProgram(cs); glUniform2i(0, x0, y0); glBindImageTexture(0, t[5], 0, GL_FALSE, 0, GL_READ_ONLY, GL_RGBA8); glBindImageTexture(1, t[5], 0, GL_FALSE, 0, GL_WRITE_ONLY, GL_RGBA8); glDispatchCompute(w, h, 1); glMemoryBarrier(GL_ALL_BARRIER_BITS); glUseProgram(was); images++;
			for (int y = y0; y < y0 + h; y++) for (int i = x0; i < x0 + w; i++) { unsigned char *o = tex[5][y][i], c[4] = { o[2], o[0], o[1], o[3] }; memcpy(o, c, 4); }
		} else if (op > 24 && q == 5) {		/* its levels, made by the GPU from the one before; the second one is looked at: the middle of 2 x 2 */
			glGenerateMipmap(GL_TEXTURE_2D); int z = rnd(4), b = 0; glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_BASE_LEVEL, 1); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAX_LEVEL, 1); glBindFramebuffer(GL_FRAMEBUFFER, f[0]); glViewport(0, 0, N, N); square(0); glReadPixels(0, 0, N / 2, N / 2, GL_RGBA, GL_UNSIGNED_BYTE, up); glViewport(0, 0, 2 * N, 2 * N); glBindFramebuffer(GL_FRAMEBUFFER, fbo); (void)z;
			glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_BASE_LEVEL, 0); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAX_LEVEL, 1000);
			for (int i = 0; i < N * N; i++) { int y = i / 4 / (N / 2), x = i / 4 % (N / 2), j = i % 4, v = (tex[5][2 * y][2 * x][j] + tex[5][2 * y][2 * x + 1][j] + tex[5][2 * y + 1][2 * x][j] + tex[5][2 * y + 1][2 * x + 1][j] + 2) / 4; b += abs(up[i] - v) > (soft[5] ? 8 : 3); tex[0][y][x][j] = up[i]; }
			if (b && !bad++) printf("step %d: %d bytes of a level wrong\n", k, b);
		}
		if (rnd(4) == 0) glFlush();
		if (rnd(near > 1 ? 40 : 12) == 0 || k == steps - 1) {
			glReadPixels(0, 0, 2 * N, 2 * N, GL_RGBA, GL_UNSIGNED_BYTE, got); reads++; int any = 0; for (int i = 0; i < nt; i++) any |= soft[i]; int b = 0, fx = 0, fy = 0;
			for (int y = 0; y < 2 * N; y++) for (int i = 0; i < 2 * N; i++) for (int j = 0; j < (near > 1 ? 3 : 4); j++) if (abs(got[y][i][j] - want[y][i][j]) > (near > 1 ? near : any ? 8 : 1)) { if (!b++) fx = i, fy = y; }
			if (b) { if (!bad++) printf("step %d: %d bytes wrong, first at %d,%d: %d %d %d %d, not %d %d %d %d\n", k, b, fx, fy, got[fy][fx][0], got[fy][fx][1], got[fy][fx][2], got[fy][fx][3], want[fy][fx][0], want[fy][fx][1], want[fy][fx][2], want[fy][fx][3]); }
			memcpy(want, got, sizeof want); if (any) for (int i = 0; i < nt; i++) if (soft[i] && i != 2) { glBindFramebuffer(GL_FRAMEBUFFER, f[i]); glReadPixels(0, 0, N, N, GL_RGBA, GL_UNSIGNED_BYTE, tex[i]); glBindFramebuffer(GL_FRAMEBUFFER, fbo); soft[i] = 0; }
		}
	}
	printf("seed %d: %d draw calls, %d reads, %d wrong, GL error %x\n", seed, draws, reads, bad, glGetError()); return bad != 0;
}
