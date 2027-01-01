/* SPDX-License-Identifier: MIT */
/* The first things that Mesa has to draw, without a window: tri SCENE OUT.ppm. EGL (surfaceless) and OpenGL ES 2, a frame of 640 x 480.
 * SCENE: 0 a triangle of three colours, 1 a textured square turned in space with a depth test off, 2 windows on top of each other (blending), 3 a loop and branches in the pixel shader, 4 a cube by indices with a depth test into a texture, that shown twice, lines (which the CPU has to draw) between two blended squares,
 * 5 a desktop: windows with round corners and a shadow, each first drawn into a picture with alpha (its values too are compared: DIR/a<k>.ppm), then laid over each other,
 * 6 what Weston does in its first frame: a strip with alpha on a cleared picture, then polygons without an area that have a texture of their own; read after each step,
 * 7 pictures bigger than the screen, 1024 x 1024 with alpha, 643 x 483 with and 1200 x 700 without: turned triangles over the seams of their parts, a scissor, drawn on after a read; their values are compared (.b<k>), then they are shown small,
 * 8 the same with 4096 x 4096, first of all a small scissor on the cleared picture,
 * 9 as GTK draws (OpenGL ES 3): rectangles by instances, their corners from gl_VertexID; whole numbers as inputs; flat colours that are the last corner's, by triangles, strips and fans, with and without indices,
 * 10 frames with round corners as in GTK: more flat inputs than a triangle has room for, fwidth() of the place, of a product and in perspective */
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES3/gl3.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
enum { W = 640, H = 480 };
static GLuint sh(GLenum t, const char *s) { GLuint o = glCreateShader(t); GLint ok; char l[4000]; glShaderSource(o, 1, &s, 0); glCompileShader(o); glGetShaderiv(o, GL_COMPILE_STATUS, &ok); if (!ok) { glGetShaderInfoLog(o, sizeof l, 0, l); printf("%s\n", l); exit(1); } return o; }
static GLuint prog(const char *v, const char *f) { GLuint p = glCreateProgram(); GLint ok; glAttachShader(p, sh(GL_VERTEX_SHADER, v)); glAttachShader(p, sh(GL_FRAGMENT_SHADER, f)); glBindAttribLocation(p, 0, "pos"); glBindAttribLocation(p, 1, "col"); glLinkProgram(p); glGetProgramiv(p, GL_LINK_STATUS, &ok); if (!ok) exit((puts("link"), 1)); glUseProgram(p); return p; }
static void quad(float x0, float y0, float x1, float y1)
{
	static float v[16]; float q[16] = { x0, y0, 0, 1, x1, y0, 1, 1, x0, y1, 0, 0, x1, y1, 1, 0 }; memcpy(v, q, sizeof v);
	glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 16, v); glVertexAttribPointer(1, 2, GL_FLOAT, GL_FALSE, 16, v + 2); glEnableVertexAttribArray(0); glEnableVertexAttribArray(1); glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
}
static void texture(GLenum filter, GLenum wrap)
{
	static unsigned char t[64][64][4]; GLuint o;
	for (int y = 0; y < 64; y++) for (int x = 0; x < 64; x++) { int c = (x / 8 + y / 8) & 1; t[y][x][0] = c ? 230 : x * 4; t[y][x][1] = c ? 200 : y * 4; t[y][x][2] = c ? 40 : 160; t[y][x][3] = 255; }
	glGenTextures(1, &o); glBindTexture(GL_TEXTURE_2D, o); glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, 64, 64, 0, GL_RGBA, GL_UNSIGNED_BYTE, t);
	glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, filter); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, filter); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, wrap); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, wrap);
}
int main(int argc, char **argv)
{
	int scene = argc > 1 ? atoi(argv[1]) : 0; EGLDisplay d = eglGetPlatformDisplay(EGL_PLATFORM_SURFACELESS_MESA, EGL_DEFAULT_DISPLAY, 0); EGLint n; EGLConfig c[64]; EGLContext x; int ok = 0;
	EGLint ca[] = { EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT, EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RED_SIZE, 8, EGL_DEPTH_SIZE, 16, EGL_NONE }, xa[] = { EGL_CONTEXT_CLIENT_VERSION, argc > 1 && atoi(argv[1]) >= 9 ? 3 : 2, EGL_NONE }, pa[] = { EGL_WIDTH, W, EGL_HEIGHT, H, EGL_NONE };
	if (!eglInitialize(d, 0, 0) || !eglBindAPI(EGL_OPENGL_ES_API) || !eglChooseConfig(d, ca, c, 64, &n) || !n) exit((printf("EGL %x\n", eglGetError()), 1));
	for (int k = 0; k < n && !ok; k++) { EGLint a; eglGetConfigAttrib(d, c[k], EGL_ALPHA_SIZE, &a); if (!a) c[0] = c[k], ok = 1; }		/* (no alpha in the frame) */
	x = eglCreateContext(d, c[0], 0, xa); EGLSurface s = eglCreatePbufferSurface(d, c[0], pa); if (!eglMakeCurrent(d, s, s, x)) exit((printf("EGL %x\n", eglGetError()), 1));
	printf("%s | %s\n", glGetString(GL_RENDERER), glGetString(GL_VERSION)); glViewport(0, 0, W, H); glClearColor(.1f, .2f, .3f, 1); glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);
	const char *VT = "attribute vec4 pos; attribute vec2 col; varying vec2 uv; uniform mat4 m; void main() { gl_Position = m * vec4(pos.xy, 0.0, 1.0); uv = col; }"; float I[16] = { 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1 };
	if (scene == 0) {
		static const float v[] = { -.8f, -.7f, 1, 0, 0, .8f, -.7f, 0, 1, 0, 0, .8f, 0, 0, 1 };
		prog("attribute vec4 pos; attribute vec3 col; varying vec3 c; void main() { gl_Position = pos; c = col; }", "precision mediump float; varying vec3 c; void main() { gl_FragColor = vec4(c, 1.0); }");
		glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 20, v); glVertexAttribPointer(1, 3, GL_FLOAT, GL_FALSE, 20, v + 2); glEnableVertexAttribArray(0); glEnableVertexAttribArray(1); glDrawArrays(GL_TRIANGLES, 0, 3);
	} else if (scene == 1) {
		GLuint p = prog(VT, "precision mediump float; varying vec2 uv; uniform sampler2D t; void main() { gl_FragColor = texture2D(t, uv * 3.0 - 1.0); }"); float a = .9f, M[16] = { cosf(a), 0, 0, .6f * sinf(a), 0, 1.2f, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1.3f };
		texture(GL_LINEAR, GL_REPEAT); glUniformMatrix4fv(glGetUniformLocation(p, "m"), 1, 0, M); quad(-.9f, -.9f, .9f, .9f);
	} else if (scene == 2) {
		GLuint p = prog(VT, "precision mediump float; varying vec2 uv; uniform sampler2D t; uniform vec4 tint; void main() { vec4 c = texture2D(t, uv) * tint; gl_FragColor = vec4(c.rgb * tint.a, tint.a); }"); texture(GL_NEAREST, GL_CLAMP_TO_EDGE);
		glUniformMatrix4fv(glGetUniformLocation(p, "m"), 1, 0, I); glEnable(GL_BLEND); glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
		for (int k = 0; k < 5; k++) { glUniform4f(glGetUniformLocation(p, "tint"), 1 - .15f * k, .5f + .1f * k, 1, k ? .6f : 1); quad(-.9f + .25f * k, -.8f + .2f * k, -.1f + .25f * k, 0 + .2f * k); }
	} else if (scene == 4) {
		static const float v[8][3] = { { -1, -1, -1 }, { 1, -1, -1 }, { 1, 1, -1 }, { -1, 1, -1 }, { -1, -1, 1 }, { 1, -1, 1 }, { 1, 1, 1 }, { -1, 1, 1 } }; static const unsigned char cl[8][4] = { { 255, 0, 0, 255 }, { 0, 255, 0, 255 }, { 0, 0, 255, 255 }, { 255, 255, 0, 255 }, { 0, 255, 255, 255 }, { 255, 0, 255, 255 }, { 255, 255, 255, 255 }, { 40, 40, 40, 255 } };
		static const unsigned short ix[36] = { 0, 1, 2, 0, 2, 3, 4, 6, 5, 4, 7, 6, 0, 5, 1, 0, 4, 5, 3, 2, 6, 3, 6, 7, 0, 3, 7, 0, 7, 4, 1, 5, 6, 1, 6, 2 }; GLuint fbo, t, rb, p;
		glGenTextures(1, &t); glBindTexture(GL_TEXTURE_2D, t); glTexImage2D(GL_TEXTURE_2D, 0, GL_RGB, 256, 200, 0, GL_RGB, GL_UNSIGNED_SHORT_5_6_5, 0); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
		glGenFramebuffers(1, &fbo); glBindFramebuffer(GL_FRAMEBUFFER, fbo); glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, t, 0); glGenRenderbuffers(1, &rb); glBindRenderbuffer(GL_RENDERBUFFER, rb); glRenderbufferStorage(GL_RENDERBUFFER, GL_DEPTH_COMPONENT16, 256, 200); glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, rb);
		printf("framebuffer %x\n", glCheckFramebufferStatus(GL_FRAMEBUFFER)); glViewport(0, 0, 256, 200); glClearColor(.5f, .5f, .4f, 1); glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT); glEnable(GL_DEPTH_TEST);
		p = prog("attribute vec3 pos; attribute vec4 col; varying vec4 c; uniform vec2 r; void main() { vec3 q = pos * (1.0 - 0.3 * step(0.0, r.y)); q = vec3(q.x * cos(r.x) + q.z * sin(r.x), q.y, q.z * cos(r.x) - q.x * sin(r.x)); q = vec3(q.x + r.y, q.y * cos(0.5) - q.z * sin(0.5), q.z * cos(0.5) + q.y * sin(0.5) + 4.0);"
			" gl_Position = vec4(q.x * 1.4, q.y * 1.8, (q.z * 11.0 - 20.0) / 9.0, q.z); c = col; }", "precision mediump float; varying vec4 c; void main() { gl_FragColor = c; }");
		glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, 0, v); glVertexAttribPointer(1, 4, GL_UNSIGNED_BYTE, GL_TRUE, 0, cl); glEnableVertexAttribArray(0); glEnableVertexAttribArray(1);
		for (int k = 0; k < 2; k++) { glUniform2f(glGetUniformLocation(p, "r"), .6f + k, k ? .5f : -.6f); glDrawElements(GL_TRIANGLES, 36, GL_UNSIGNED_SHORT, ix); }
		glBindFramebuffer(GL_FRAMEBUFFER, 0); glViewport(0, 0, W, H); glDisable(GL_DEPTH_TEST); p = prog(VT, "precision mediump float; varying vec2 uv; uniform sampler2D t; uniform float a; void main() { gl_FragColor = vec4(texture2D(t, uv).rgb, a); }"); glUniformMatrix4fv(glGetUniformLocation(p, "m"), 1, 0, I); glUniform1f(glGetUniformLocation(p, "a"), 1); quad(-.9f, -.9f, .5f, .5f);
		GLuint l = prog("attribute vec2 pos; void main() { gl_Position = vec4(pos, 0.0, 1.0); }", "precision mediump float; void main() { gl_FragColor = vec4(1.0, 0.8, 0.1, 1.0); }"); static const float ln[] = { -1, -1, 1, 1, -1, 1, 1, -1, -.9f, .02f, .9f, .02f }; glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 0, ln); glDisableVertexAttribArray(1); glUseProgram(l); glDrawArrays(GL_LINES, 0, 6);
		glUseProgram(p); glUniform1f(glGetUniformLocation(p, "a"), .7f); glEnable(GL_BLEND); glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA); quad(-.2f, -.2f, .9f, .9f);
	} else if (scene == 5) {
		static const float wall[3][4] = { { .16f, .3f, .42f, 1 }, { .5f, .35f, .2f, 1 }, { .2f, .45f, .3f, 1 } }; GLuint fbo, t[3], win, flat, lay; const int N = 8;
		win = prog("attribute vec2 pos; varying vec2 p; void main() { gl_Position = vec4(pos, 0.0, 1.0); p = (pos * 0.5 + 0.5) * vec2(256.0, 200.0); }",
			"precision highp float; varying vec2 p; uniform vec4 c; void main() { vec2 q = abs(p - vec2(128.0, 100.0)) - vec2(100.0, 72.0); float d = length(max(q, 0.0)); float a = clamp(12.5 - d, 0.0, 1.0); float s = 0.4 * clamp((26.0 - d) / 14.0, 0.0, 1.0);"
			" vec3 k = p.y > 160.0 ? c.rgb * 0.5 : c.rgb + 0.1 * floor(p.x / 16.0) / 16.0; gl_FragColor = vec4(k * a, a + s * (1.0 - a)); }");
		flat = prog("attribute vec2 pos; void main() { gl_Position = vec4(pos, 0.0, 1.0); }", "precision mediump float; uniform vec4 c; void main() { gl_FragColor = c; }"); lay = prog(VT, "precision mediump float; varying vec2 uv; uniform sampler2D t; void main() { gl_FragColor = texture2D(t, uv); }");
		glGenFramebuffers(1, &fbo); glGenTextures(3, t); glBindFramebuffer(GL_FRAMEBUFFER, fbo); glViewport(0, 0, 256, 200);
		for (int k = 0; k < 3; k++) {
			glBindTexture(GL_TEXTURE_2D, t[k]); glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, 256, 200, 0, GL_RGBA, GL_UNSIGNED_BYTE, 0); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
			glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, t[k], 0); glClearColor(0, 0, 0, 0); glClear(GL_COLOR_BUFFER_BIT); glUseProgram(win); glUniform4fv(glGetUniformLocation(win, "c"), 1, wall[k]); glEnable(GL_BLEND); glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA); quad(-1, -1, 1, 1);
			glUseProgram(flat); glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA); for (int j = 0; j < 5; j++) { glUniform4f(glGetUniformLocation(flat, "c"), .9f, .9f, .8f, .25f * j); quad(-.6f + .22f * j, -.5f, -.42f + .22f * j, .3f - .1f * k); }
			unsigned char a[256 * 200 * 4]; char name[600]; FILE *o; glReadPixels(0, 0, 256, 200, GL_RGBA, GL_UNSIGNED_BYTE, a); snprintf(name, sizeof name, "%s.a%d", argv[2], k); if (strcmp(argv[2], "/dev/null") && (o = fopen(name, "wb"))) fwrite(a, sizeof a, 1, o), fclose(o);
		}
		glBindFramebuffer(GL_FRAMEBUFFER, 0); glViewport(0, 0, W, H); glUseProgram(lay); glUniformMatrix4fv(glGetUniformLocation(lay, "m"), 1, 0, I); glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
		for (int k = 0; k < N; k++) { float x = -1 + 2 * (8 + 50 * k) / 640.f, y = 1 - 2 * (210 + 35 * k + (k & 1) * 20) / 480.f; glBindTexture(GL_TEXTURE_2D, t[k % 3]); quad(x, y, x + 512 / 640.f, y + 400 / 480.f); }
	} else if (scene == 9) {
		struct { float r[4]; unsigned char c[4]; unsigned kind; } in[60]; for (int k = 0; k < 60; k++) { in[k].r[0] = -.95f + .19f * (k % 10); in[k].r[1] = .85f - .17f * (k / 10); in[k].r[2] = .17f; in[k].r[3] = .15f; in[k].c[0] = 4 * k; in[k].c[1] = 255 - 3 * k; in[k].c[2] = k * 37; in[k].c[3] = k % 3 ? 255 : 128; in[k].kind = k % 4; }
		GLuint b, p = prog("#version 300 es\nprecision highp float; layout(location = 0) in vec4 r; layout(location = 1) in vec4 c; layout(location = 2) in uint kind; layout(location = 3) in vec4 two; flat out vec4 fc; flat out uint fk; out vec2 uv; void main() { vec2 q = vec2(gl_VertexID & 1, (gl_VertexID == 2 || gl_VertexID >= 4) ? 1 : 0);"
			" if (gl_VertexID == 3) q = vec2(1.0, 0.0); if (gl_VertexID == 4) q = vec2(0.0, 1.0); uv = q; gl_Position = vec4(r.xy + q * r.zw + vec2(0.0, 0.004 * float(gl_InstanceID % 5)), 0.0, 1.0); fc = vec4(c.rgb * two.x, c.a); fk = kind; }",
			"#version 300 es\nprecision highp float; flat in vec4 fc; flat in uint fk; in vec2 uv; out vec4 o; void main() { float a = fk == 0u ? 1.0 : fk == 1u ? step(0.3, uv.x) : fk == 2u ? step(length(uv - 0.5), 0.5) : uv.y; o = vec4(fc.rgb, fc.a) * a; }");
		static const float two[] = { 1, 0, 0, 0, .6f, 0, 0, 0 }; glUseProgram(p); glGenBuffers(1, &b); glBindBuffer(GL_ARRAY_BUFFER, b); glBufferData(GL_ARRAY_BUFFER, sizeof in, in, GL_STATIC_DRAW); glVertexAttribPointer(0, 4, GL_FLOAT, GL_FALSE, sizeof *in, 0); glVertexAttribPointer(1, 4, GL_UNSIGNED_BYTE, GL_TRUE, sizeof *in, (void *)16);
		glVertexAttribIPointer(2, 1, GL_UNSIGNED_INT, sizeof *in, (void *)20); glBindBuffer(GL_ARRAY_BUFFER, 0); glVertexAttribPointer(3, 4, GL_FLOAT, GL_FALSE, 0, two); for (int k = 0; k < 4; k++) glEnableVertexAttribArray(k), glVertexAttribDivisor(k, k == 3 ? 30 : 1);
		glEnable(GL_BLEND); glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA); glDrawArraysInstanced(GL_TRIANGLES, 0, 6, 60); for (int k = 0; k < 4; k++) glVertexAttribDivisor(k, 0), glDisableVertexAttribArray(k);
		GLuint l = prog("#version 300 es\nprecision highp float; layout(location = 0) in vec2 pos; layout(location = 1) in vec3 col; uniform vec2 d; flat out vec3 c; void main() { gl_Position = vec4(pos * 0.28 + d, 0.0, 1.0); c = col; }", "#version 300 es\nprecision highp float; flat in vec3 c; out vec4 o; void main() { o = vec4(c, 1.0); }");
		static const float v[] = { -1, -1, -1, 1, 0, -1, 0, 1, 1, -1, 1, 1 }, f[] = { 0, 0, 1, 0, .7f, .7f, 0, 1, -.7f, .7f, -1, 0 }, c[] = { 1, 0, 0, 0, 1, 0, 0, 0, 1, 1, 1, 0, 0, 1, 1, 1, 0, 1 }; static const unsigned short x[] = { 5, 4, 3, 2, 1, 0 }; glUseProgram(l); glVertexAttribPointer(1, 3, GL_FLOAT, GL_FALSE, 0, c); glEnableVertexAttribArray(0); glEnableVertexAttribArray(1); glDisable(GL_BLEND);
		for (int k = 0; k < 6; k++) { int m = k % 3 == 0 ? GL_TRIANGLES : k % 3 == 1 ? GL_TRIANGLE_STRIP : GL_TRIANGLE_FAN; glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 0, k % 3 == 2 ? f : v); glUniform2f(glGetUniformLocation(l, "d"), -.65f + .65f * (k % 3), -.35f - .4f * (k / 3)); if (k < 3) glDrawArrays(m, 0, 6); else glDrawElements(m, 6, GL_UNSIGNED_SHORT, x); }
	} else if (scene == 10) {
		GLuint p = prog("#version 300 es\nprecision highp float; uniform vec4 at, b[4]; uniform float tilt; out vec2 pos; out vec3 mixed; flat out vec4 o, i, ro, ri, ca, cb; void main() { vec2 q = vec2(gl_VertexID & 1, gl_VertexID >> 1); pos = at.xy + q * at.zw; mixed = vec3(q, q.x * 2.0);"
			" vec4 g = vec4(at.xy + 4.0, at.xy + at.zw - 4.0); o = g; i = g + vec4(b[0].x, b[0].y, -b[0].z, -b[0].w); ro = b[1]; ri = max(b[1] - b[0], 0.0); ca = b[2]; cb = b[3]; float w = 1.0 + tilt * q.x; gl_Position = vec4((pos / vec2(320.0, -240.0) + vec2(-1.0, 1.0)) * w, 0.0, w); }",
			"#version 300 es\nprecision highp float; in vec2 pos; in vec3 mixed; flat in vec4 o, i, ro, ri, ca, cb; uniform float grid; out vec4 c; float d(vec4 r, vec4 k, vec2 p) { vec2 m = 0.5 * (r.xy + r.zw), h = 0.5 * (r.zw - r.xy), q = p - m; float a = q.x < 0.0 ? (q.y < 0.0 ? k.x : k.w) : (q.y < 0.0 ? k.y : k.z); q = abs(q) - h + a; return min(max(q.x, q.y), 0.0) + length(max(q, 0.0)) - a; }"
			" void main() { vec2 f = fwidth(pos); float s = max(f.x, f.y), a = clamp(0.5 - d(o, ro, pos) / s, 0.0, 1.0), e = clamp(0.5 - d(i, ri, pos) / s, 0.0, 1.0); vec4 k = mix(ca, cb, e); if (grid > 0.0) { vec2 g = mixed.xy * mixed.z * grid, v = abs(fract(g) - 0.5) / fwidth(g); k.rgb = mix(k.rgb, vec3(1.0), clamp(1.0 - min(v.x, v.y), 0.0, 1.0)); } c = vec4(k.rgb, 1.0) * k.a * a; }");
		static const float r[5][22] = { { 10, 10, 200, 120, 2, 2, 2, 2, 12, 12, 12, 12, .8f, .3f, .2f, 1, 1, 1, .9f, 1, 0, 0 }, { 230, 10, 180, 120, 1, 6, 12, 3, 30, 8, 0, 20, .2f, .5f, .9f, 1, .1f, .1f, .2f, .5f, 0, 0 }, { 430, 10, 200, 120, 1, 1, 1, 1, 40, 40, 40, 40, 1, 1, 1, .6f, 0, .4f, .2f, .8f, 6, 0 },
			{ 10, 150, 300, 300, 8, 8, 8, 8, 60, 60, 60, 60, 1, .8f, .2f, 1, .1f, .2f, .5f, 1, 7, 0 }, { 330, 150, 300, 300, 8, 8, 8, 8, 60, 60, 60, 60, 1, .8f, .2f, 1, .1f, .2f, .5f, 1, 7, 1.5f } };
		glEnable(GL_BLEND); glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA); for (int k = 0; k < 5; k++) { glUniform4fv(glGetUniformLocation(p, "at"), 1, r[k]); glUniform4fv(glGetUniformLocation(p, "b"), 4, r[k] + 4); glUniform1f(glGetUniformLocation(p, "grid"), r[k][20]); glUniform1f(glGetUniformLocation(p, "tilt"), r[k][21]); glDrawArrays(GL_TRIANGLE_STRIP, 0, 4); }
	} else if (scene == 11) {					/* whole numbers divided by numbers, all 32 bits of them: the quotients and remainders folded to a colour */
		prog("#version 300 es\nlayout(location = 0) in vec4 pos; layout(location = 1) in vec2 col; out vec2 uv; void main() { gl_Position = vec4(pos.xy, 0.0, 1.0); uv = col; }",
			"#version 300 es\nprecision highp float; precision highp int; in vec2 uv; out vec4 o; void main() { uint x = uint(uv.x * 640.0), y = uint(uv.y * 480.0), a = y < 160u ? y * 640u + x : (y * 640u + x) * 2654435761u; int s = int(a); uint q, r;"
			" int k = int(x >> 6); if (k == 0) { q = a / 3u; r = a % 3u; } else if (k == 1) { q = a / 7u; r = a % 7u; } else if (k == 2) { q = a / 255u; r = a % 255u; } else if (k == 3) { q = a / 1000u; r = a % 1000u; } else if (k == 4) { q = a / 641u; r = a % 5u; }"
			" else if (k == 5) { q = uint(s / 10); r = uint(s % 10); } else if (k == 6) { q = uint(s / 13); r = uint(s % 13); } else if (k == 7) { q = uint(s / -7); r = uint(s % 100); } else { q = a / 65537u; r = a % 60u; }"
			" q ^= q >> 16; q ^= q >> 8; r ^= r >> 8; o = vec4(float(q & 255u) / 255.0, float(r & 255u) / 255.0, float((q ^ r) >> 4 & 15u) / 15.0, 1.0); }"); quad(-1, -1, 1, 1);
	} else if (scene == 6) {
		static unsigned char q[32][640][4], one[4] = { 255, 255, 255, 255 }; GLuint t[2], p = prog(VT, "precision mediump float; varying vec2 uv; uniform sampler2D t; void main() { gl_FragColor = texture2D(t, uv); }"); glUniformMatrix4fv(glGetUniformLocation(p, "m"), 1, 0, I);
		for (int y = 0; y < 32; y++) for (int k = 0; k < 640; k++) { int a = k % 40 < 20 ? 170 : 255; q[y][k][0] = k * a / 640; q[y][k][1] = 90 * a / 255; q[y][k][2] = y * 8 * a / 255; q[y][k][3] = a; }
		glGenTextures(2, t);
		for (int k = 0; k < 2; k++) {
			glBindTexture(GL_TEXTURE_2D, t[k]); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
			if (k) glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, 1, 1, 0, GL_RGBA, GL_UNSIGNED_BYTE, one); else glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, 640, 32, 0, GL_RGBA, GL_UNSIGNED_BYTE, 0), glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 640, 32, GL_RGBA, GL_UNSIGNED_BYTE, q);
		}
		glBindTexture(GL_TEXTURE_2D, t[0]); glEnable(GL_BLEND); glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA); quad(-1, 1 - 64 / 480.f, 1, 1);
		glDisable(GL_BLEND); glBindTexture(GL_TEXTURE_2D, t[1]); quad(-1, 1, 1, 1); quad(-1, -1, -1, 1);
	} else if (scene == 7 || scene == 8) {
		static const int all[4][3] = { { 1024, 1024, 1 }, { 643, 483, 1 }, { 1200, 700, 0 }, { 4096, 4096, 1 } }; const int (*size)[3] = all + (scene == 8 ? 3 : 0); GLuint fbo, t[3], p = prog(VT, "precision mediump float; varying vec2 uv; uniform sampler2D t; uniform float a; void main() { gl_FragColor = texture2D(t, uv) * a; }"); glGenFramebuffers(1, &fbo); glGenTextures(3, t); texture(GL_NEAREST, GL_REPEAT); GLint pic; glGetIntegerv(GL_TEXTURE_BINDING_2D, &pic);
		for (int k = 0; k < (scene == 8 ? 1 : 3); k++) {
			int w = size[k][0], h = size[k][1]; GLenum f = size[k][2] ? GL_RGBA : GL_RGB, ty = size[k][2] ? GL_UNSIGNED_BYTE : GL_UNSIGNED_SHORT_5_6_5; glBindTexture(GL_TEXTURE_2D, t[k]); glTexImage2D(GL_TEXTURE_2D, 0, f, w, h, 0, f, ty, 0); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE); glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
			glBindFramebuffer(GL_FRAMEBUFFER, fbo); glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, t[k], 0); glViewport(0, 0, w, h); glClearColor(0, .25f, .5f, .5f); glClear(GL_COLOR_BUFFER_BIT); glBindTexture(GL_TEXTURE_2D, pic); glEnable(GL_BLEND); glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA); unsigned char *a = malloc(w * h * 4);
			for (int j = 0; j < 3; j++) {
				float r = .4f + .5f * j, M[16] = { cosf(r), sinf(r), 0, 0, -sinf(r), cosf(r), 0, 0, 0, 0, 1, 0, 0, 0, 0, 1 }; glUniformMatrix4fv(glGetUniformLocation(p, "m"), 1, 0, M); glUniform1f(glGetUniformLocation(p, "a"), 1 - .25f * j); if (j == 1 || (scene == 8 && !j)) glEnable(GL_SCISSOR_TEST), glScissor(w / 5, h / 7, w * 3 / 4, h / 2); quad(-.8f + .1f * j, -.7f, .8f, .6f + .1f * j); glDisable(GL_SCISSOR_TEST);
				if (j) { char name[600]; FILE *o; glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE, a); snprintf(name, sizeof name, "%s.b%d", argv[2], 2 * k + j - 1); if (strcmp(argv[2], "/dev/null") && (o = fopen(name, "wb"))) fwrite(a, w * h, 4, o), fclose(o); }
			}
			free(a); glDisable(GL_BLEND); glBindFramebuffer(GL_FRAMEBUFFER, 0); glViewport(0, 0, W, H); glBindTexture(GL_TEXTURE_2D, t[k]); glUniformMatrix4fv(glGetUniformLocation(p, "m"), 1, 0, I); glUniform1f(glGetUniformLocation(p, "a"), 1); quad(-1 + .67f * k, -.6f, -.37f + .67f * k, .6f);
		}
	} else {
		prog("attribute vec4 pos; attribute vec2 col; varying vec2 uv; void main() { gl_Position = vec4(pos.xy, 0.0, 1.0); uv = col; }",
			"precision highp float; varying vec2 uv; void main() { vec2 c = uv * vec2(3.0, 2.4) - vec2(2.2, 1.2), z = vec2(0.0); float n = 0.0; for (int k = 0; k < 40; k++) { if (dot(z, z) > 4.0) break; z = vec2(z.x * z.x - z.y * z.y, 2.0 * z.x * z.y) + c; n += 1.0; }"
			" if (n > 39.5) { if (length(uv - 0.5) > 0.45) discard; gl_FragColor = vec4(0.0, 0.0, 0.1, 1.0); } else gl_FragColor = vec4(0.5 + 0.5 * sin(n * 0.35), sqrt(n / 40.0), 0.5 + 0.5 * cos(n * 0.2), 1.0); }"); quad(-1, -1, 1, 1);
	}
	static unsigned char o[H][W][4]; glReadPixels(0, 0, W, H, GL_RGBA, GL_UNSIGNED_BYTE, o); printf("error %x\n", glGetError()); FILE *f = fopen(argc > 2 ? argv[2] : "tri.ppm", "wb"); fprintf(f, "P6\n%d %d\n255\n", W, H);
	for (int y = H - 1; y >= 0; y--) for (int a = 0; a < W; a++) fwrite(o[y][a], 1, 3, f);
	fclose(f); eglMakeCurrent(d, 0, 0, 0); eglDestroyContext(d, x); eglTerminate(d); return 0;
}
