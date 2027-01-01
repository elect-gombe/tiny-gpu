/* SPDX-License-Identifier: MIT */
/* divt: divisions and remainders by numbers in a fragment shader, 256 x 128 values of 32 bits, compared with the CPU. TINYGPU_DEBUG=3 says "draw by the CPU" where the GPU did not draw: there nothing was tested. (gl_FragCoord sends a shader to the CPU; the place comes from the corners instead) */
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES3/gl3.h>
#include <fcntl.h>
#include <gbm.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
enum { W = 256, H = 128 };
static GLuint sh(GLenum t, const char *s) { GLuint o = glCreateShader(t); GLint ok; char l[900]; glShaderSource(o, 1, &s, 0); glCompileShader(o); glGetShaderiv(o, GL_COMPILE_STATUS, &ok); if (!ok) { glGetShaderInfoLog(o, 900, 0, l); puts(l); exit(1); } return o; }
static const struct { const char *e; } T[] = { { "n % 5u" }, { "n / 7u" }, { "n / 10u" }, { "n % 1000u" }, { "m / 7u" }, { "m % 5u" }, { "m / 641u" }, { "uint(int(m) / 10)" }, { "uint(int(m >> 1) % 7)" }, { "uint(int(n) / -3)" } };
static unsigned want(int k, unsigned n, unsigned m) { switch (k) { case 0: return n % 5; case 1: return n / 7; case 2: return n / 10; case 3: return n % 1000; case 4: return m / 7; case 5: return m % 5; case 6: return m / 641; case 7: return (int)m / 10; case 8: return (int)(m >> 1) % 7; default: return (int)n / -3; } }
int main(void)
{
	struct gbm_device *g = gbm_create_device(open("/dev/dri/card0", O_RDWR)); EGLDisplay d = eglGetPlatformDisplay(EGL_PLATFORM_GBM_KHR, g, 0); EGLint k; EGLConfig c; EGLint ca[] = { EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT, EGL_SURFACE_TYPE, 0, EGL_NONE }, xa[] = { EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE }; EGLContext x; int all = 0;
	if (!eglInitialize(d, 0, 0) || !eglBindAPI(EGL_OPENGL_ES_API) || !eglChooseConfig(d, ca, &c, 1, &k) || !(x = eglCreateContext(d, c, 0, xa)) || !eglMakeCurrent(d, 0, 0, x)) return 1;
	GLuint t, f; glGenTextures(1, &t); glBindTexture(GL_TEXTURE_2D, t); glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, W, H, 0, GL_RGBA, GL_UNSIGNED_BYTE, 0); glGenFramebuffers(1, &f); glBindFramebuffer(GL_FRAMEBUFFER, f); glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, t, 0); glViewport(0, 0, W, H);
	static const float v[] = { -1, -1, 1, -1, -1, 1, 1, 1 }; static unsigned char got[H][W][4];
	for (unsigned i = 0; i < sizeof T / sizeof *T; i++) for (int part = 0; part < 2; part++) {
		char s[900]; snprintf(s, sizeof s, "#version 300 es\nprecision highp float; precision highp int; in vec2 q; out vec4 o; void main() { uint n = uint(q.x) + uint(q.y) * 256u, m = n * 2654435761u; uint r = (%s) >> %du; o = vec4(float(r & 255u), float(r >> 8u & 255u), 0., 255.) / 255.; }", T[i].e, 16 * part);
		GLuint p = glCreateProgram(); glAttachShader(p, sh(GL_VERTEX_SHADER, "#version 300 es\nlayout(location = 0) in vec2 p; out vec2 q; void main() { q = (p + 1.) * vec2(128, 64); gl_Position = vec4(p, 0, 1); }")); glAttachShader(p, sh(GL_FRAGMENT_SHADER, s)); glLinkProgram(p); glUseProgram(p); glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 0, v); glEnableVertexAttribArray(0); glClear(GL_COLOR_BUFFER_BIT); glDrawArrays(GL_TRIANGLE_STRIP, 0, 4); glReadPixels(0, 0, W, H, GL_RGBA, GL_UNSIGNED_BYTE, got);
		int bad = 0; for (unsigned y = 0; y < H; y++) for (unsigned q = 0; q < W; q++) { unsigned n = q + 256 * y, r = want(i, n, n * 2654435761u) >> 16 * part & 65535; bad += got[y][q][0] != (r & 255) || got[y][q][1] != r >> 8; }
		all += bad; printf("%s (%s half): %d of %d wrong\n", T[i].e, part ? "upper" : "lower", bad, W * H); glDeleteProgram(p);
	}
	printf("in all %d wrong, GL error %x\n", all, glGetError()); return all != 0;
}
