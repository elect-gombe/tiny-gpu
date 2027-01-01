/* SPDX-License-Identifier: MIT */
/* cap OUT FILE.shader_test ..: GTK's programs (GSK's OpenGL renderer) as Mesa wrote them down (MESA_SHADER_CAPTURE_PATH=dir), each compiled and used once for four rectangles, and the picture written to
 * OUT/FILE.ppm. With TINYGPU=model TINYGPU_DEBUG=2: does the GPU's compiler take them, and how long do they become? Without: what the picture should be. The inputs get values by their names (GTK 4.24).
 * gcc -I$MESA/include cap.c libEGL.so libGLESv2.so */
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES3/gl3.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
enum { W = 640, H = 480, N = 4 };

static GLuint shader(int kind, char *text) { GLuint s = glCreateShader(kind); GLint ok; char log[2000]; glShaderSource(s, 1, (const char **)&text, 0); glCompileShader(s); glGetShaderiv(s, GL_COMPILE_STATUS, &ok); if (!ok) glGetShaderInfoLog(s, sizeof log, 0, log), printf("%s\n", log); return s; }
/* column `c` of the input `n` for rectangle k */
static void value(const char *n, int c, int k, int shadow, float *v)
{
	static const float rw[N][4] = { { 20, 20, 20, 20 }, { 60, 30, 10, 0 }, { 90, 90, 90, 90 }, { 130, 5, 130, 5 } }, rh[N][4] = { { 20, 20, 20, 20 }, { 20, 50, 10, 0 }, { 60, 60, 60, 60 }, { 95, 5, 95, 5 } }, bw[N][4] = { { 1, 1, 1, 1 }, { 4, 12, 20, 8 }, { 10, 10, 10, 10 }, { 0, 5, 30, 0 } };
	float x = 20 + 310 * (k & 1) + .25f * k, y = 20 + 235 * (k >> 1), w = 270, h = 200, in = shadow ? 40 : 0, s = shadow ? .6f : 1;

	memset(v, 0, 16);
	if (!strcmp(n, "in_bounds") || !strcmp(n, "in_tex_rect")) v[0] = x, v[1] = y, v[2] = w, v[3] = h;
	else if (!strcmp(n, "in_outline")) { if (!c) v[0] = x + in, v[1] = y + in, v[2] = w - 2 * in, v[3] = h - 2 * in; else for (int j = 0; j < 4; j++) v[j] = s * (c == 1 ? rw : rh)[k][j]; }
	else if (!strcmp(n, "in_border_widths")) memcpy(v, bw[k], 16);
	else if (!strcmp(n, "in_inside_offset")) v[0] = k == 1 ? 3 : 0, v[1] = k == 1 ? -2 : 0;
	else if (!strcmp(n, "in_shadow_offset_shadow_spread_blur_radius")) v[0] = 6, v[1] = 4 * k, v[2] = 5, v[3] = 6 + 6 * k;
	else if (!strcmp(n, "in_start_end")) v[0] = x + 10, v[1] = y + 10 * k, v[2] = x + w - 20, v[3] = y + 60 * k;
	else if (!strcmp(n, "in_offsets0")) v[0] = 0, v[1] = .2f, v[2] = .3f, v[3] = .5f;
	else if (!strcmp(n, "in_offsets1")) v[0] = .7f, v[1] = .9f, v[2] = 1;
	else if (!strncmp(n, "in_hints", 8)) v[0] = .5f, v[1] = .3f, v[2] = .8f, v[3] = .5f;
	else { unsigned q = 5381 + 77 * k; for (; *n; n++) q = q * 33 + *n; for (int j = 0; j < 4; j++) v[j] = j == 3 ? .7f + .1f * k : (q >> (8 * j) & 255) / 255.f; }
}
/* the programs with plain uniforms (wlroots: `pos`, WebKit: `a_vertex`): four pictures, each a fan of four triangles around its middle, a little askew, the later ones see-through */
static void plain(GLuint p, int at)
{
	static float f[12][4]; static const float e[5][2] = { { 0, 0 }, { 1, 0 }, { 1, 1 }, { 0, 1 }, { 0, 0 } }; GLint m, sz, l; GLenum ty; char name[300];
	for (int q = 0; q < 4; q++) { float *a = f[3 * q]; a[0] = a[1] = .5f; a[2] = (e[q][0] + e[q + 1][0]) / 2; a[3] = (e[q][1] + e[q + 1][1]) / 2; for (int j = 0; j < 2; j++) for (int i = 0; i < 4; i++) a[4 + 4 * j + i] = e[q + j][i & 1]; }
	glBufferData(GL_ARRAY_BUFFER, sizeof f, f, GL_STATIC_DRAW); glEnableVertexAttribArray(at); glVertexAttribDivisor(at, 0); glVertexAttribPointer(at, 4, GL_FLOAT, GL_FALSE, 0, 0);
	for (int k = 0; k < 4; k++) {
		float x = 20 + 310 * (k & 1) + .25f * k, y = 20 + 235 * (k >> 1), w = 270, h = 200; glGetProgramiv(p, GL_ACTIVE_UNIFORMS, &m);
		const float proj[9] = { 2 * w / W, .02f * k, 2 * x / W - 1, 0, -2 * h / H, 1 - 2 * y / H, 0, 0, 1 }, tex[9] = { .9f, .1f, .03f, -.1f, .9f, .12f, 0, 0, 1 }, view[16] = { w, 5 * k, 0, 0, -6 * k, h, 0, 0, 0, 0, 1, 0, x + 6 * k, y, 0, 1 }, one[16] = { 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1 }, to[16] = { 2.f / W, 0, 0, 0, 0, -2.f / H, 0, 0, 0, 0, 1, 0, -1, 1, 0, 1 };
		for (int i = 0; i < m; i++) {
			glGetActiveUniform(p, i, sizeof name, 0, &sz, &ty, name); if ((l = glGetUniformLocation(p, name)) < 0) continue;
			if (ty == GL_FLOAT_MAT3) glUniformMatrix3fv(l, 1, GL_FALSE, strcmp(name, "proj") ? tex : proj);
			else if (ty == GL_FLOAT_MAT4) glUniformMatrix4fv(l, 1, GL_FALSE, strstr(name, "modelView") ? view : strstr(name, "rojection") ? to : one);
			else if (ty == GL_FLOAT) glUniform1f(l, k ? .95f - .2f * k : 1);
			else if (ty == GL_FLOAT_VEC4) { float a = k ? .95f - .2f * k : 1; glUniform4f(l, .9f * a, .5f * a, .2f * a, a); }
		}
		glDrawArrays(GL_TRIANGLES, 0, 12);
	}
}
int main(int n, char **v)
{
	EGLDisplay d = eglGetPlatformDisplay(EGL_PLATFORM_SURFACELESS_MESA, 0, 0); EGLConfig c; EGLint k, ca[] = { EGL_RENDERABLE_TYPE, EGL_OPENGL_ES3_BIT, EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RED_SIZE, 8, EGL_NONE }, xa[] = { EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE }, pa[] = { EGL_WIDTH, W, EGL_HEIGHT, H, EGL_NONE };

	eglInitialize(d, 0, 0); eglBindAPI(EGL_OPENGL_ES_API); eglChooseConfig(d, ca, &c, 1, &k); EGLContext x = eglCreateContext(d, c, 0, xa); EGLSurface s = eglCreatePbufferSurface(d, c, pa); if (!eglMakeCurrent(d, s, s, x)) return printf("EGL\n"), 1;
	/* mvp, scale, colour volumes, the mask's rectangle, the clip */
	static const float push[40] = { 2.f / W, 0, 0, 0, 0, -2.f / H, 0, 0, 0, 0, 1, 0, -1, 1, 0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, W, H, 30.5f, 27.25f, 575, 420, 40, 40, 40, 40, 40, 40, 40, 40 };
	static unsigned char pic[64][64][4], out[H][W][4]; GLuint ub, vb, tx; for (int y = 0; y < 64; y++) for (int a = 0; a < 64; a++) { pic[y][a][0] = 4 * a; pic[y][a][1] = 4 * y; pic[y][a][2] = (a ^ y) & 8 ? 200 : 40; pic[y][a][3] = 255; }
	glGenTextures(1, &tx); for (int j = 0; j < 4; j++) { glActiveTexture(GL_TEXTURE0 + j); glBindTexture(GL_TEXTURE_2D, tx); } glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, 64, 64, 0, GL_RGBA, GL_UNSIGNED_BYTE, pic); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
	glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
	glGenBuffers(1, &ub); glGenBuffers(1, &vb); glBindBuffer(GL_ARRAY_BUFFER, vb); glBindBufferBase(GL_UNIFORM_BUFFER, 0, ub); glBufferData(GL_UNIFORM_BUFFER, sizeof push, push, GL_STATIC_DRAW); glEnable(GL_BLEND); glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
	for (int j = 2; j < n; j++) {
		FILE *f = fopen(v[j], "rb"); char *t = calloc(1, 1 << 20), *a, *b, *e, name[600]; GLint ok, m; if (!f) return 1; m = fread(t, 1, (1 << 20) - 1, f); fclose(f); fprintf(stderr, "== %s\n", v[j]);
		if (!(a = strstr(t, "[vertex shader]\n")) || !(b = strstr(t, "[fragment shader]\n"))) continue;
		a += 16; *b = 0; b += 18; if ((e = strstr(b, "\n[test]")) || (e = strstr(b, "\n[vertex"))) *e = 0;
		GLuint p = glCreateProgram(); glAttachShader(p, shader(GL_VERTEX_SHADER, a)); glAttachShader(p, shader(GL_FRAGMENT_SHADER, b)); glLinkProgram(p); glGetProgramiv(p, GL_LINK_STATUS, &ok); if (!ok) { fprintf(stderr, "no link\n"); continue; }
		glUseProgram(p); glGetProgramiv(p, GL_ACTIVE_UNIFORM_BLOCKS, &m); for (int i = 0; i < m; i++) glUniformBlockBinding(p, i, 0);
		int shadow = glGetAttribLocation(p, "in_shadow_offset_shadow_spread_blur_radius") >= 0, frame = shadow || glGetAttribLocation(p, "in_border_widths") >= 0; static float data[16][N][4]; for (int i = 0; i < 16; i++) glDisableVertexAttribArray(i);
		glGetProgramiv(p, GL_ACTIVE_ATTRIBUTES, &m); for (int i = 0; i < m; i++) {
			GLint sz, at; GLenum ty; glGetActiveAttrib(p, i, 200, 0, &sz, &ty, name); if ((at = glGetAttribLocation(p, name)) < 0) continue;
			for (int q = 0; q < (ty == GL_FLOAT_MAT3x4 ? 3 : 1); q++) { for (int r = 0; r < N; r++) value(name, q, r, shadow, data[at + q][r]); glEnableVertexAttribArray(at + q); glVertexAttribDivisor(at + q, 1); glVertexAttribPointer(at + q, 4, GL_FLOAT, GL_FALSE, 0, (void *)((char *)data[at + q] - (char *)data)); }
		}
		glBufferData(GL_ARRAY_BUFFER, sizeof data, data, GL_STATIC_DRAW); glClearColor(.1f, .2f, .3f, 1); glClear(GL_COLOR_BUFFER_BIT); GLint own = glGetAttribLocation(p, "pos"); if (own < 0) own = glGetAttribLocation(p, "a_vertex");
		if (own >= 0) plain(p, own); else glDrawArraysInstanced(GL_TRIANGLES, 0, frame ? 48 : 6, N); glReadPixels(0, 0, W, H, GL_RGBA, GL_UNSIGNED_BYTE, out); if (glGetError()) fprintf(stderr, "GL error\n");
		e = strrchr(v[j], '/'); snprintf(name, sizeof name, "%s/%s.ppm", v[1], e ? e + 1 : v[j]); if ((f = fopen(name, "wb"))) { fprintf(f, "P6\n%d %d\n255\n", W, H); for (int y = H - 1; y >= 0; y--) for (int i = 0; i < W; i++) fwrite(out[y][i], 1, 3, f); fclose(f); }
		free(t);
	}
	return 0;
}
