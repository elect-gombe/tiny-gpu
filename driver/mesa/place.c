/* SPDX-License-Identifier: MIT */
/* place OUT.ppm [W H [fbo]]: gl_FragCoord in all its parts, for a picture by the CPU and one by the GPU to compare: x, y (from below), the depth, and w of a sheet that leans back. Six columns: x and y with fract(), y over the height, z, w, steps (dFdx, dFdy), and squares.
 * (Nothing in front of something else: a depth does not last from one program to the next.) Pictures of more than 1024 x 1024 are more than one of the GPU's. With "fbo" it is drawn into a texture (the other way up) */
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES2/gl2.h>
#include <stdio.h>
#include <stdlib.h>
static GLuint sh(GLenum t, const char *s) { GLuint o = glCreateShader(t); GLint ok; char l[4000]; glShaderSource(o, 1, &s, 0); glCompileShader(o); glGetShaderiv(o, GL_COMPILE_STATUS, &ok); if (!ok) { glGetShaderInfoLog(o, 4000, 0, l); puts(l); exit(1); } return o; }
static const char *FS[] = { "vec4(fract(c.x / 64.0), fract(c.y / 64.0), fract((c.x + c.y) / 256.0), 1.0)", "vec4(c.y / H, c.x / W, 1.0 - c.y / H, 1.0)", "vec4(c.z, fract(c.z * 4.0), 0.5, 1.0)", "vec4(c.w, fract(c.w * 8.0), 0.0, 1.0)", "vec4(0.5 + 0.25 * dFdx(c.x * 0.5 + c.y), 0.5 + 0.25 * dFdy(c.x * 0.5 + c.y), fract(c.y / 32.0), 1.0)", "vec4(mod(floor(c.x / 8.0) + floor(c.y / 8.0), 2.0), c.z, 0.2, 1.0)" };
int main(int argc, char **argv)
{
	const int W = argc > 3 ? atoi(argv[2]) : 640, H = argc > 3 ? atoi(argv[3]) : 480; EGLDisplay d = eglGetPlatformDisplay(EGL_PLATFORM_SURFACELESS_MESA, EGL_DEFAULT_DISPLAY, 0); EGLint n; EGLConfig c; unsigned char *px = malloc(W * H * 4); char t[1000];
	EGLint ca[] = { EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT, EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RED_SIZE, 8, EGL_DEPTH_SIZE, 16, EGL_NONE }, xa[] = { EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE }, pa[] = { EGL_WIDTH, W, EGL_HEIGHT, H, EGL_NONE };
	eglInitialize(d, 0, 0); eglBindAPI(EGL_OPENGL_ES_API); if (!eglChooseConfig(d, ca, &c, 1, &n) || !n) return 1; EGLContext x = eglCreateContext(d, c, 0, xa); EGLSurface s = eglCreatePbufferSurface(d, c, pa); if (!eglMakeCurrent(d, s, s, x)) return 1;
	if (argc > 4) { GLuint f, q, z; glGenTextures(1, &q); glBindTexture(GL_TEXTURE_2D, q); glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, W, H, 0, GL_RGBA, GL_UNSIGNED_BYTE, 0); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST); glGenFramebuffers(1, &f); glBindFramebuffer(GL_FRAMEBUFFER, f);
		glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, q, 0); glGenRenderbuffers(1, &z); glBindRenderbuffer(GL_RENDERBUFFER, z); glRenderbufferStorage(GL_RENDERBUFFER, GL_DEPTH_COMPONENT16, W, H); glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, z); }
	GLuint vs = sh(GL_VERTEX_SHADER, "attribute vec4 p; void main() { gl_Position = p; }"); glViewport(0, 0, W, H); glEnableVertexAttribArray(0); glClearColor(.1f, .2f, .3f, 1); glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT); glEnable(GL_DEPTH_TEST);
	for (int k = 0; k < 6; k++) {
		const float a = -1 + k / 3.f, b = a + 1 / 3.f, y = .95f, v[] = { a, -y, -.9f, 1, b, -y, -.7f, 1, 3 * a, 3 * y, 2.1f, 3, 3 * b, 3 * y, 2.7f, 3 };      /* (the far edge has w = 3) */
		snprintf(t, sizeof t, "#extension GL_OES_standard_derivatives : enable\nprecision highp float; void main() { vec4 c = gl_FragCoord; const float W = %d.0, H = %d.0; gl_FragColor = %s; }", W, H, FS[k]);
		GLuint p = glCreateProgram(); glAttachShader(p, vs); glAttachShader(p, sh(GL_FRAGMENT_SHADER, t)); glBindAttribLocation(p, 0, "p"); glLinkProgram(p); glUseProgram(p); glVertexAttribPointer(0, 4, GL_FLOAT, 0, 0, v); glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
	}
	glReadPixels(0, 0, W, H, GL_RGBA, GL_UNSIGNED_BYTE, px); FILE *f = fopen(argv[1], "wb"); fprintf(f, "P6\n%d %d\n255\n", W, H); for (int y = H - 1; y >= 0; y--) for (int q = 0; q < W; q++) fwrite(px + 4 * (y * W + q), 1, 3, f); fclose(f);
	printf("%s, error %x\n", glGetString(GL_RENDERER), glGetError()); return 0;
}
