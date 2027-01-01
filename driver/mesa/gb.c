/* SPDX-License-Identifier: MIT */
/* gb: the GPU's time for full pictures: milliseconds a layer (640 x 480), and the sum of the last picture of each kind. Compare programs by it: TINYGPU_MORE=3 is without LD2 and ST2, TINYGPU_WAIT_ALL=1 without the wait fields. The pictures have to have the same sum */
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES3/gl3.h>
#include <fcntl.h>
#include <gbm.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
enum { W = 640, H = 480, G = 24 };
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e3 + t.tv_nsec * 1e-6; }
static GLuint sh(GLenum t, const char *s) { GLuint o = glCreateShader(t); GLint ok; char l[900]; glShaderSource(o, 1, &s, 0); glCompileShader(o); glGetShaderiv(o, GL_COMPILE_STATUS, &ok); if (!ok) { glGetShaderInfoLog(o, 900, 0, l); puts(l); exit(1); } return o; }
#define HEAD "#version 300 es\nprecision highp float; in vec2 q; in vec4 c; flat in vec4 f; flat in vec4 g; uniform sampler2D s; uniform vec4 u[4]; out vec4 o; void main() { "
static const struct { const char *name, *fs; int blend, grid; } T[] = {
	{ "colours      ", HEAD "o = c; }", 0, 1 },
	{ "texture      ", HEAD "o = texture(s, q); }", 0, 1 },
	{ "tex. blended ", HEAD "o = texture(s, q) * c; }", 1, 1 },
	{ "round box    ", HEAD "vec2 p = abs(q * f.xy - f.zw) - g.xy + g.z; float d = length(max(p, 0.)) + min(max(p.x, p.y), 0.) - g.z; float a = clamp(.5 - d, 0., 1.); o = mix(u[0], c, a) * a; }", 1, 1 },
	{ "many numbers ", HEAD "vec4 v = c * u[0] + f * u[1] + g * u[2] + u[3]; o = clamp(v * .125 + c * .5, 0., 1.); }", 0, 1 },
	{ "1152 triangl.", HEAD "o = c * f.x * .002; }", 0, G } };
int main(int n, char **a)
{
	struct gbm_device *g = gbm_create_device(open("/dev/dri/card0", O_RDWR)); EGLDisplay d = eglGetPlatformDisplay(EGL_PLATFORM_GBM_KHR, g, 0); EGLint k; EGLConfig c; EGLint ca[] = { EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT, EGL_SURFACE_TYPE, 0, EGL_NONE }, xa[] = { EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE }; EGLContext x; const int L = n > 1 ? atoi(a[1]) : 12;
	if (!eglInitialize(d, 0, 0) || !eglBindAPI(EGL_OPENGL_ES_API) || !eglChooseConfig(d, ca, &c, 1, &k) || !(x = eglCreateContext(d, c, 0, xa)) || !eglMakeCurrent(d, 0, 0, x)) return 1;
	GLuint t[2], f; static unsigned char px[H][W][4]; static float v[6 * G * G][16]; glGenTextures(2, t); for (int y = 0; y < 256; y++) for (int q = 0; q < 256; q++) for (int j = 0; j < 4; j++) ((unsigned char *)px)[4 * (256 * y + q) + j] = (q * (j + 3) ^ y * 5) & 255;
	glBindTexture(GL_TEXTURE_2D, t[1]); glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, 256, 256, 0, GL_RGBA, GL_UNSIGNED_BYTE, px); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
	glBindTexture(GL_TEXTURE_2D, t[0]); glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, W, H, 0, GL_RGBA, GL_UNSIGNED_BYTE, 0); glGenFramebuffers(1, &f); glBindFramebuffer(GL_FRAMEBUFFER, f); glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, t[0], 0); glViewport(0, 0, W, H); glBindTexture(GL_TEXTURE_2D, t[1]);
	GLuint b; glGenBuffers(1, &b); glBindBuffer(GL_ARRAY_BUFFER, b);
	for (unsigned i = 0; i < sizeof T / sizeof *T; i++) {
		GLuint p = glCreateProgram(); glAttachShader(p, sh(GL_VERTEX_SHADER, "#version 300 es\nlayout(location = 0) in vec4 p; layout(location = 1) in vec4 pc; layout(location = 2) in vec4 pf; layout(location = 3) in vec4 pg; out vec2 q; out vec4 c; flat out vec4 f; flat out vec4 g; void main() { q = p.zw; c = pc; f = pf; g = pg; gl_Position = vec4(p.xy, 0, 1); }")); glAttachShader(p, sh(GL_FRAGMENT_SHADER, T[i].fs)); glLinkProgram(p); glUseProgram(p);
		static const float u[16] = { .2, .4, .6, .8, .001, .002, .001, .002, .01, .02, .01, .02, .1, .1, .2, .3 }; glUniform4fv(glGetUniformLocation(p, "u"), 4, u); const int q = T[i].grid, m = 6 * q * q;
		for (int j = 0; j < m; j++) { static const int cx[] = { 0, 1, 0, 1, 1, 0 }, cy[] = { 0, 0, 1, 0, 1, 1 }; const float e = (float)(j / 6 % q + cx[j % 6]) / q, h = (float)(j / 6 / q + cy[j % 6]) / q; const float w[16] = { 2 * e - 1, 2 * h - 1, e, h, e, h, 1 - e, .7, W, H, W / 2, H / 2, W / 2 - 9, H / 2 - 9, 40, 1 }; for (int z = 0; z < 16; z++) v[j][z] = w[z]; }
		glBufferData(GL_ARRAY_BUFFER, m * sizeof *v, v, GL_STATIC_DRAW); for (int z = 0; z < 4; z++) glVertexAttribPointer(z, 4, GL_FLOAT, GL_FALSE, 64, (void *)(size_t)(16 * z)), glEnableVertexAttribArray(z);
		if (T[i].blend) glEnable(GL_BLEND), glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA); else glDisable(GL_BLEND);
		double best = 1e9; for (int r = 0; r < 6; r++) { glClearColor(.1, .2, .3, 1); glClear(GL_COLOR_BUFFER_BIT); glFinish(); double s = now(); for (int l = 0; l < L; l++) glDrawArrays(GL_TRIANGLES, 0, m); glFinish(); s = now() - s; if (s < best) best = s; }
		glReadPixels(0, 0, W, H, GL_RGBA, GL_UNSIGNED_BYTE, px); unsigned sum = 1; for (unsigned j = 0; j < sizeof px; j++) sum = sum * 16777619 ^ ((unsigned char *)px)[j]; printf("%s %6.2f ms a layer, picture %08x, error %x\n", T[i].name, best / L, sum, glGetError());
	}
	return 0;
}
