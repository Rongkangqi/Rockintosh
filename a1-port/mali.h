// SPDX-License-Identifier: MIT
// Host presentation for the A1. Only the XRGB guest display aperture is mapped.
// Do not save frame contents. Pixel verification runs only for scripted tests.
#include <wayland-egl.h>
#include <EGL/egl.h>
#include <GLES3/gl3.h>
#include <dirent.h>

static EGLDisplay egl;
static EGLSurface window;
static EGLContext context;
static struct wl_egl_window *native;
static GLuint program,texture;
static unsigned full,partial,checks,visible_checks;
static uint64_t upload_bytes,pixels_checked;
static int64_t first_frame,last_frame;
static int fbw,fbh;

static int mali_open(void) {
    DIR *d=opendir("/proc/self/fd");
    if (!d) return 0;
    int found=0;
    struct dirent *entry;
    while ((entry=readdir(d))!=NULL) {
        char path[32];
        ssize_t n=readlinkat(dirfd(d),entry->d_name,path,sizeof path);
        if (n==10 && !memcmp(path,"/dev/mali0",10)) { found=1; break; }
    }
    closedir(d);
    return found;
}

static void require_egl(int ok,const char *where) {
    if (!ok) { fprintf(stderr,"egl_error=%x\n",eglGetError()); check(0,where); }
}
static GLuint compile(GLenum type,const char *src) {
    GLuint s=glCreateShader(type);
    glShaderSource(s,1,&src,NULL);
    glCompileShader(s);
    GLint ok=0;
    glGetShaderiv(s,GL_COMPILE_STATUS,&ok);
    check(ok,"GLES shader");
    return s;
}
static void init_gpu(struct wl_display *d,int w,int h) {
    egl=eglGetDisplay(d);
    EGLint major,minor;
    require_egl(egl!=EGL_NO_DISPLAY && eglInitialize(egl,&major,&minor),"initialize");
    require_egl(eglBindAPI(EGL_OPENGL_ES_API),"API");
    const EGLint attributes[]={
        EGL_SURFACE_TYPE,EGL_WINDOW_BIT,EGL_RENDERABLE_TYPE,EGL_OPENGL_ES3_BIT,
        EGL_RED_SIZE,8,EGL_GREEN_SIZE,8,EGL_BLUE_SIZE,8,EGL_ALPHA_SIZE,8,
        EGL_SAMPLE_BUFFERS,0,EGL_NONE
    };
    const EGLint version[]={EGL_CONTEXT_CLIENT_VERSION,3,EGL_NONE};
    EGLConfig config;
    EGLint n=0;
    require_egl(eglChooseConfig(egl,attributes,&config,1,&n) && n==1,"config");
    context=eglCreateContext(egl,config,EGL_NO_CONTEXT,version);
    require_egl(context!=EGL_NO_CONTEXT,"context");
    native=wl_egl_window_create(surface,w,h);
    check(native!=NULL,"Wayland EGL window");
    window=eglCreateWindowSurface(egl,config,native,NULL);
    require_egl(window!=EGL_NO_SURFACE && eglMakeCurrent(egl,window,window,context),"window");
    require_egl(eglSwapInterval(egl,1),"swap interval");
    const char *renderer=(const char *)glGetString(GL_RENDERER);
    check(renderer && !strcmp(renderer,"Mali-G52"),"expected RK3576 GPU");
    GLint major_gl=0,minor_gl=0;
    glGetIntegerv(GL_MAJOR_VERSION,&major_gl);
    glGetIntegerv(GL_MINOR_VERSION,&minor_gl);
    check(major_gl==3,"ES version");
    check(mali_open(),"Mali device descriptor");
    printf("renderer=Mali-G52 device=mali0 egl=%d.%d gles=%d.%d\n",major,minor,major_gl,minor_gl);
    GLuint vs=compile(GL_VERTEX_SHADER,
        "#version 300 es\n"
        "void main(){vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);"
        "gl_Position=vec4(p*2.-1.,0.,1.);}");
    // Match the software viewer's integer scaling and the input transform.
    // gl_FragCoord starts at bottom left. The guest starts at top left.
    GLuint fs=compile(GL_FRAGMENT_SHADER,
        "#version 300 es\n"
        "precision highp float;precision highp int;uniform highp sampler2D tex;"
        "uniform ivec4 area;out vec4 color;"
        "void main(){ivec2 p=ivec2(gl_FragCoord.xy)-area.xy;"
        "p.y=area.w-1-p.y;ivec2 at=p*textureSize(tex,0)/area.zw;"
        "color=vec4(texelFetch(tex,at,0).bgr,1.);}");
    program=glCreateProgram();
    glAttachShader(program,vs); glAttachShader(program,fs);
    glLinkProgram(program);
    GLint ok=0;
    glGetProgramiv(program,GL_LINK_STATUS,&ok);
    check(ok,"GLES link");
    glDeleteShader(vs); glDeleteShader(fs);
    glUseProgram(program);
    glUniform1i(glGetUniformLocation(program,"tex"),0);
    glUniform4i(glGetUniformLocation(program,"area"),box.x,h-box.y-box.h,box.w,box.h);
    glViewport(box.x,h-box.y-box.h,box.w,box.h);
    glDisable(GL_DITHER); glDisable(GL_BLEND);
    glClearColor(0,0,0,1);
    glGenTextures(1,&texture); glBindTexture(GL_TEXTURE_2D,texture);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_NEAREST);
    check(glGetError()==GL_NO_ERROR,"GLES setup");
}

static struct area damage(const uint32_t *old,const uint32_t *img,int w,int h) {
    int left=w,right=0,top=h,bottom=0;
    for (int y=0;y<h;y++) {
        size_t off=(size_t)y*w;
        if (!memcmp(old+off,img+off,w*4)) continue;
        int i=0,j=w;
        while (i<left && old[off+i]==img[off+i]) i++;
        while (j>right && old[off+j-1]==img[off+j-1]) j--;
        if (i<left) left=i;
        if (j>right) right=j;
        if (y<top) top=y;
        bottom=y+1;
    }
    if (bottom==0) return (struct area){0,0,0,0};
    return (struct area){left,top,right-left,bottom-top};
}

static void gpu_check(const uint32_t *img,int sw,int sh,int calibration) {
    int w=target->w,h=target->h;
    uint8_t *pixels=malloc((size_t)w*h*4);
    check(pixels!=NULL,"readback memory");
    glReadPixels(0,0,w,h,GL_RGBA,GL_UNSIGNED_BYTE,pixels);
    check(glGetError()==GL_NO_ERROR,"readback");
    unsigned mismatch=0,nonblack=0;
    for (int y=0;y<h;y++) for (int x=0;x<w;x++) {
        uint32_t expected=0;
        int i=x-box.x,j=y-box.y;
        if (i>=0 && j>=0 && i<box.w && j<box.h)
            expected=img[(j*sh/box.h)*sw+i*sw/box.w]&0xffffff;
        const uint8_t *p=pixels+4*((h-1-y)*w+x);
        if (expected!=((unsigned)p[0]<<16|(unsigned)p[1]<<8|p[2]) || p[3]!=255) mismatch++;
        nonblack+=expected!=0;
    }
    free(pixels);
    if (mismatch) fprintf(stderr,"pixel_mismatches=%u\n",mismatch);
    check(!mismatch,"RGB, orientation or margins");
    if (calibration) {
        check(nonblack>0,"color test");
        puts("offscreen_rgb=exact");
        return;
    }
    pixels_checked+=(uint64_t)w*h;
    checks++;
    visible_checks+=nonblack>0;
}

// Verify all channels and both axes even for a monochrome boot image.
// Do not swap this buffer. The guest frame replaces it before presentation.
static void color_check(void) {
    enum { W=37,H=29 };
    uint32_t ramp[W*H];
    for (unsigned y=0;y<H;y++) for (unsigned x=0;x<W;x++)
        ramp[y*W+x]=((x*7)<<16)|((y*9)<<8)|((y*17+x*3)&255);
    glTexImage2D(GL_TEXTURE_2D,0,GL_RGBA8,W,H,0,GL_RGBA,GL_UNSIGNED_BYTE,ramp);
    glClear(GL_COLOR_BUFFER_BIT);
    glDrawArrays(GL_TRIANGLES,0,3);
    gpu_check(ramp,W,H,1);
}

static void gpu_draw(struct wl_display *d,const uint32_t *img,const uint32_t *old,int w,int h) {
    struct area a={0,0,w,h};
    if (!native) {
        init_gpu(d,target->w,target->h);
        fbw=w; fbh=h;
        if (scripted) color_check();
        glTexStorage2D(GL_TEXTURE_2D,1,GL_RGBA8,w,h);
    } else {
        a=damage(old,img,w,h);
        check(a.w>0 && a.h>0,"empty update");
    }
    // GLES 3 supports row stride, so subrectangles need no repacking.
    glPixelStorei(GL_UNPACK_ROW_LENGTH,w);
    glTexSubImage2D(GL_TEXTURE_2D,0,a.x,a.y,a.w,a.h,GL_RGBA,GL_UNSIGNED_BYTE,
                    img+(size_t)a.y*w+a.x);
    glPixelStorei(GL_UNPACK_ROW_LENGTH,0);
    glClear(GL_COLOR_BUFFER_BIT);
    glDrawArrays(GL_TRIANGLES,0,3);
    check(glGetError()==GL_NO_ERROR,"upload or draw");
    if (a.w==w && a.h==h) full++; else partial++;
    upload_bytes+=(uint64_t)a.w*a.h*4;
    if (scripted) gpu_check(img,w,h,0);
}
static void gpu_swap(void) {
    require_egl(eglSwapBuffers(egl,window),"swap");
    last_frame=ms();
    if (!first_frame) first_frame=last_frame;
}
static void gpu_close(void) {
    if (!native) return;
    printf("full=%u partial=%u uploaded=%llu full_equivalent=%llu span_ms=%lld\n",
           full,partial,(unsigned long long)upload_bytes,(unsigned long long)fbw*fbh*4*changes,
           (long long)(last_frame-first_frame));
    if (scripted)
        printf("verified_frames=%u nonblack=%u verified_pixels=%llu mismatches=0\n",
               checks,visible_checks,(unsigned long long)pixels_checked);
    glDeleteTextures(1,&texture); glDeleteProgram(program);
    eglMakeCurrent(egl,EGL_NO_SURFACE,EGL_NO_SURFACE,EGL_NO_CONTEXT);
    eglDestroySurface(egl,window); eglDestroyContext(egl,context);
    wl_egl_window_destroy(native); eglTerminate(egl);
    if (scripted) check(visible_checks>=2 && partial && changes==full+partial &&
                        checks==changes && !pending,"missing GPU evidence");
}
