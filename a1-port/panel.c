// SPDX-License-Identifier: MIT
// Read one fixed region of the QEMU RAM file. Never pass guest RAM to Weston.
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <signal.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#include <wayland-client.h>
#include "xdg.h"
#include "present.h"

enum { W=480, H=800, BYTES=W*H*4, FB_OFF=0x11000000 };
static struct wl_compositor *compositor;
static struct wl_shm *shm;
static struct xdg_wm_base *wm;
static struct wp_presentation *presentation;
static struct wl_output *output;
static struct wl_display *display;
static int ready,pending,matched;
static unsigned presented,discarded,refresh,flags;
static volatile sig_atomic_t done;
static void stop(int sig) { done=1; }
static void check(int ok,const char *why) {
    if (!ok) { fprintf(stderr,"[PANEL] %s\n",why); exit(2); }
}
static void ping(void *data,struct xdg_wm_base *base,uint32_t serial) {
    xdg_wm_base_pong(base,serial);
}
static const struct xdg_wm_base_listener wm_cb={ping};
static void global(void *d,struct wl_registry *r,uint32_t name,const char *iface,uint32_t ver) {
    if (!strcmp(iface,"wl_compositor") && ver>=3)
        compositor=wl_registry_bind(r,name,&wl_compositor_interface,3);
    if (!strcmp(iface,"wl_shm")) shm=wl_registry_bind(r,name,&wl_shm_interface,1);
    if (!strcmp(iface,"xdg_wm_base")) {
        wm=wl_registry_bind(r,name,&xdg_wm_base_interface,1);
        xdg_wm_base_add_listener(wm,&wm_cb,NULL);
    }
    if (!strcmp(iface,"wp_presentation"))
        presentation=wl_registry_bind(r,name,&wp_presentation_interface,1);
    if (!strcmp(iface,"wl_output")) {
        check(!output,"requires a single active output");
        output=wl_registry_bind(r,name,&wl_output_interface,1);
    }
}
static void removed(void *d,struct wl_registry *r,uint32_t id) { done=1; }
static const struct wl_registry_listener reg_cb={global,removed};
static void configure(void *d,struct xdg_surface *s,uint32_t serial) {
    xdg_surface_ack_configure(s,serial); ready=1;
}
static const struct xdg_surface_listener surf_cb={configure};
static void resize(void *d,struct xdg_toplevel *t,int32_t w,int32_t h,struct wl_array *states) {
    check((!w&&!h)||(w==W && h==H),"unexpected size");
}
static void close_window(void *d,struct xdg_toplevel *t) { done=1; }
static const struct xdg_toplevel_listener top_cb={.configure=resize,.close=close_window};
static void release_buffer(void *d,struct wl_buffer *buf) { *(int *)d=0; }
static const struct wl_buffer_listener buf_cb={release_buffer};
static void sync_output(void *d,struct wp_presentation_feedback *f,struct wl_output *out) {
    if (out==output) matched++;
}
static void shown(void *d,struct wp_presentation_feedback *f,uint32_t hi,uint32_t lo,
                  uint32_t ns,uint32_t rate,uint32_t sh,uint32_t sl,uint32_t events) {
    pending=0; refresh=rate; flags=events;
    if (++presented==1) {
        printf("[PANEL] presented %ux%u refresh_ns=%u flags=%x output_match=%d\n",W,H,rate,events,matched);
        fflush(stdout);
    }
    wp_presentation_feedback_destroy(f);
}
static void dropped(void *d,struct wp_presentation_feedback *f) {
    pending=0; discarded++; wp_presentation_feedback_destroy(f);
}
static const struct wp_presentation_feedback_listener feedback={sync_output,shown,dropped};
static void dispatch(void) {
    if (wl_display_dispatch(display)<0) { if (!done) check(0,"dispatch"); }
}
static uint32_t crc(const unsigned char *data) {
    uint32_t c=~0u;
    for (unsigned i=0;i<BYTES;i++) {
        c^=data[i];
        for (int b=0;b<8;b++) c=(c>>1)^((c&1)?0xedb88320:0);
    }
    return ~c;
}
int main(int argc,char **argv) {
    check(argc==2,"supply virt memory file");
    struct sigaction sa={.sa_handler=stop};
    sigaction(SIGTERM,&sa,NULL); sigaction(SIGINT,&sa,NULL);
    int fd=open(argv[1],O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    struct stat st;
    check(fd>=0 && !fstat(fd,&st) && S_ISREG(st.st_mode) && st.st_size==1792LL*1024*1024,
          "unexpected memory file");
    const volatile uint32_t *fb=mmap(NULL,BYTES,PROT_READ,MAP_SHARED,fd,FB_OFF);
    check(fb!=MAP_FAILED,"mmap"); close(fd);
    // Do not cover the host desktop before a visible pixel arrives.
    int visible=0;
    while (!done && !visible) {
        for (unsigned i=0;i<W*H;i++) if (fb[i]&0xffffff) {visible=1; break;}
        if (!visible) usleep(100000);
    }
    if (done) return 3;
    display=wl_display_connect(NULL);
    check(display!=NULL,"connect");
    struct wl_registry *registry=wl_display_get_registry(display);
    wl_registry_add_listener(registry,&reg_cb,NULL);
    check(wl_display_roundtrip(display)>=0 && compositor && shm && wm && presentation && output,"Wayland globals");
    int mem=memfd_create("a1-scanout",MFD_CLOEXEC);
    check(mem>=0 && !ftruncate(mem,2*BYTES),"double buffer");
    unsigned char *buf=mmap(NULL,2*BYTES,PROT_READ|PROT_WRITE,MAP_SHARED,mem,0);
    check(buf!=MAP_FAILED,"buffer mapping");
    struct wl_shm_pool *pool=wl_shm_create_pool(shm,mem,2*BYTES);
    struct wl_buffer *frames[2];
    int busy[2]={0,0};
    for (int i=0;i<2;i++) {
        frames[i]=wl_shm_pool_create_buffer(pool,i*BYTES,W,H,W*4,WL_SHM_FORMAT_XRGB8888);
        wl_buffer_add_listener(frames[i],&buf_cb,&busy[i]);
    }
    wl_shm_pool_destroy(pool); close(mem);
    struct wl_surface *surface=wl_compositor_create_surface(compositor);
    struct xdg_surface *xs=xdg_wm_base_get_xdg_surface(wm,surface);
    xdg_surface_add_listener(xs,&surf_cb,NULL);
    struct xdg_toplevel *top=xdg_surface_get_toplevel(xs);
    xdg_toplevel_add_listener(top,&top_cb,NULL);
    xdg_toplevel_set_title(top,"DshanPi A1 - XNU");
    xdg_toplevel_set_fullscreen(top,output);
    wl_surface_commit(surface);
    while (!ready&&!done) dispatch();
    unsigned next=0;
    uint32_t last=0;
    int first=1;
    while (!done) {
        if (pending||busy[next]) { dispatch(); continue; }
        unsigned char *view=buf+next*BYTES;
        memcpy(view,(const void *)fb,BYTES);
        if (first || memcmp(view,buf+(next^1)*BYTES,BYTES)) {
            last=crc(view);
            printf("[PANEL] submit CRC32=%08x\n",last); fflush(stdout);
        }
        first=0;
        struct wp_presentation_feedback *f=wp_presentation_feedback(presentation,surface);
        wp_presentation_feedback_add_listener(f,&feedback,NULL);
        busy[next]=pending=1;
        wl_surface_attach(surface,frames[next],0,0);
        wl_surface_damage(surface,0,0,W,H);
        wl_surface_commit(surface);
        wl_display_flush(display);
        next^=1;
        usleep(100000);
    }
    xdg_toplevel_destroy(top); xdg_surface_destroy(xs); wl_surface_destroy(surface);
    wl_display_flush(display); wl_display_disconnect(display);
    printf("[PANEL] presented=%u discarded=%u matched=%d flags=%x refresh_ns=%u last=%08x\n",
           presented,discarded,matched,flags,refresh,last);
    return !presented;
}
