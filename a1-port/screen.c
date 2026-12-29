// SPDX-License-Identifier: MIT
// Present the XNU boot framebuffer on one named Weston output. Only accept
// touch for this surface. Keyboard forwarding requires the separate focus build.
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <signal.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <poll.h>
#include <errno.h>
#include <time.h>
#include <unistd.h>
#include <wayland-client.h>
#include "xdg.h"
#include "present.h"
#include "output.h"
#if !defined(A1_MENU) && !defined(A1_RX)
#include "screen_io.h"
#endif

enum { OFF=0x11000000, MAX_OUTPUTS=8 };
struct head {
    struct wl_output *wl;
    struct zxdg_output_v1 *info;
    uint32_t id;
    char name[64];
    int w,h;
};
static struct head heads[MAX_OUTPUTS],*target;
static unsigned count;
static struct wl_compositor *comp;
static struct wl_shm *shm;
static struct xdg_wm_base *wm;
static struct zxdg_output_manager_v1 *manager;
static struct wp_presentation *present;
static struct wl_surface *surface;
#if !defined(A1_MENU) && !defined(A1_RX)
static struct wl_touch *touch;
static struct area box;
static int live,probe,configured,pending,matched_this,attached,enabled,drag;
static int32_t finger;
static int px,py;
static unsigned shown,matched,discarded,changes,contacts;
#else
static int configured,pending,matched_this,attached;
static unsigned shown,matched,discarded;
#endif
static volatile sig_atomic_t done;
static void stop(int sig) { done=1; }
static void check(int ok,const char *why) {
    if (!ok) { fprintf(stderr,"[screen] failed %s\n",why); exit(2); }
}
static int64_t ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC,&t);
    return t.tv_sec*1000LL+t.tv_nsec/1000000;
}
#ifdef A1_RX
static void caps(void *d,struct wl_seat *seat,uint32_t flags) {}
#elif defined(A1_MENU)
static void caps(void *d,struct wl_seat *seat,uint32_t flags);
#else
static void end_drag(void) {
    if (drag) { drag=0; check(pointer_event(px,py,0),"release"); }
}
static void move_to(int x,int y,int button) {
    px=axis_value(x-box.x,box.w);
    py=axis_value(y-box.y,box.h);
    check(pointer_event(px,py,button),"pointer");
}
static void begin_drag(int32_t id,int x,int y) {
    if (drag || !enabled || x<box.x || y<box.y || x>=box.x+box.w || y>=box.y+box.h) return;
    finger=id; drag=1;
    move_to(x,y,1); contacts++;
}
#ifdef A1_FOCUS
#include "focus.h"
#endif
static void down(void *d,struct wl_touch *t,uint32_t sn,uint32_t ts,struct wl_surface *s,
                 int32_t id,wl_fixed_t x,wl_fixed_t y) {
    if (live && s==surface) begin_drag(id,wl_fixed_to_int(x),wl_fixed_to_int(y));
}
static void up(void *d,struct wl_touch *t,uint32_t sn,uint32_t ts,int32_t id) {
    if (live && drag && id==finger) end_drag();
}
static void motion(void *d,struct wl_touch *t,uint32_t ts,int32_t id,wl_fixed_t x,wl_fixed_t y) {
    if (live && drag && id==finger) move_to(wl_fixed_to_int(x),wl_fixed_to_int(y),-1);
}
static void frame(void *d,struct wl_touch *t) {}
static void cancel(void *d,struct wl_touch *t) { if (live) end_drag(); }
static const struct wl_touch_listener touch_cb={
    .down=down,.up=up,.motion=motion,.frame=frame,.cancel=cancel
};
static void caps(void *d,struct wl_seat *seat,uint32_t flags) {
#ifdef A1_FOCUS
    keyboard_caps(seat,flags);
#endif
    if (flags&WL_SEAT_CAPABILITY_TOUCH) {
        if (!touch) {
            touch=wl_seat_get_touch(seat);
            wl_touch_add_listener(touch,&touch_cb,NULL);
        }
    } else if (touch) {
        if (live) end_drag();
        wl_touch_release(touch); touch=NULL;
    }
}
#endif
static void seat_name(void *d,struct wl_seat *s,const char *name) {}
static const struct wl_seat_listener seat_cb={caps,seat_name};
static void ping(void *d,struct xdg_wm_base *m,uint32_t sn) { xdg_wm_base_pong(m,sn); }
static const struct xdg_wm_base_listener wm_cb={ping};
static void global(void *d,struct wl_registry *r,uint32_t id,const char *name,uint32_t ver) {
    if (!strcmp(name,"wl_compositor") && ver>=3) comp=wl_registry_bind(r,id,&wl_compositor_interface,3);
    if (!strcmp(name,"wl_shm")) shm=wl_registry_bind(r,id,&wl_shm_interface,1);
    if (!strcmp(name,"xdg_wm_base")) {
        wm=wl_registry_bind(r,id,&xdg_wm_base_interface,1);
        xdg_wm_base_add_listener(wm,&wm_cb,NULL);
    }
    if (!strcmp(name,"wp_presentation")) present=wl_registry_bind(r,id,&wp_presentation_interface,1);
    if (!strcmp(name,"zxdg_output_manager_v1") && ver>=2)
        manager=wl_registry_bind(r,id,&zxdg_output_manager_v1_interface,2);
    if (!strcmp(name,"wl_output") && count<MAX_OUTPUTS) {
        heads[count].id=id;
        heads[count++].wl=wl_registry_bind(r,id,&wl_output_interface,1);
    }
    if (!strcmp(name,"wl_seat") && ver>=5 && !attached) {
        struct wl_seat *seat=wl_registry_bind(r,id,&wl_seat_interface,5);
        wl_seat_add_listener(seat,&seat_cb,NULL); attached=1;
    }
}
static void removed(void *d,struct wl_registry *r,uint32_t id) {
    if (target && id==target->id) done=1;
}
static const struct wl_registry_listener reg_cb={global,removed};
static void position(void *d,struct zxdg_output_v1 *o,int32_t x,int32_t y) {}
static void size(void *d,struct zxdg_output_v1 *o,int32_t w,int32_t h) {
    struct head *a=d;
    if (a==target && (a->w!=w || a->h!=h)) done=1;
    a->w=w; a->h=h;
}
static void info_done(void *d,struct zxdg_output_v1 *o) {}
static void name(void *d,struct zxdg_output_v1 *o,const char *s) {
    struct head *a=d;
    snprintf(a->name,sizeof a->name,"%s",s);
}
static void description(void *d,struct zxdg_output_v1 *o,const char *s) {}
static const struct zxdg_output_v1_listener info_cb={position,size,info_done,name,description};
static void configure(void *d,struct xdg_surface *s,uint32_t sn) {
    xdg_surface_ack_configure(s,sn); configured=1;
}
static const struct xdg_surface_listener surf_cb={configure};
static void resize(void *d,struct xdg_toplevel *t,int32_t w,int32_t h,struct wl_array *states) {
    if ((w||h) && (target->w!=w || target->h!=h)) done=1;
}
static void close_window(void *d,struct xdg_toplevel *t) { done=1; }
static const struct xdg_toplevel_listener top_cb={.configure=resize,.close=close_window};
#ifndef A1_GPU
static void release(void *d,struct wl_buffer *buf) { *(int *)d=0; }
static const struct wl_buffer_listener buf_cb={release};
#endif
static void sync_out(void *d,struct wp_presentation_feedback *f,struct wl_output *o) {
    if (o==target->wl) matched_this=1;
}
static void on_screen(void *d,struct wp_presentation_feedback *f,uint32_t hi,uint32_t lo,
                      uint32_t ns,uint32_t rate,uint32_t sh,uint32_t sl,uint32_t flags) {
    pending=0;
    matched+=matched_this;
    if (++shown==1) printf("displayed=%s refresh_ns=%u flags=%u matched=%d\n",
                           target->name,rate,flags,matched_this);
    wp_presentation_feedback_destroy(f);
}
static void dropped(void *d,struct wp_presentation_feedback *f) {
    pending=0; ++discarded; wp_presentation_feedback_destroy(f);
}
static const struct wp_presentation_feedback_listener feedback={sync_out,on_screen,dropped};
#ifdef A1_RX
#include "rx-view.h"
#elif defined(A1_MENU)
#include "menu.h"
#else
static int hid_ready(const char *path) {
    FILE *fp=fopen(path,"r");
    if (!fp) return 0;
    char line[1024];
    int n=0;
#ifdef A1_USB_WAIT
    int mounted=0;
#ifdef A1_SELECT
    char volume[64]={0};
    int property=0;
#endif
    while (fgets(line,sizeof line,fp)) {
        // Ignore an incomplete line at the end of the growing serial log.
        if (!strchr(line,'\n')) continue;
#ifdef A1_SELECT
        if (strstr(line,"Waiting on ") && strstr(line,"IOMedia") &&
            strstr(line,"IOPropertyMatch") && strstr(line,"UUID")) property=1;
        const char *root=strstr(line,"BSD root: disk");
        unsigned disk,slice;
        if (property && root &&
            sscanf(root,"BSD root: disk%3us%3u",&disk,&slice)==2)
            snprintf(volume,sizeof volume,"disk%us%u mount-complete volume ramdisk",disk,slice);
        if (volume[0] && strstr(line,volume)) mounted=1;
#else
        if (strstr(line,"disk1s1 mount-complete volume ramdisk")) mounted=1;
#endif
        if (strstr(line,"IOUSBHostHIDDevice") &&
            strstr(line,"open by IOHIDEventDriver:")) n++;
    }
    fclose(fp);
    return mounted && n==2;
#elif defined(A1_LOCAL)
    // This gates the monitor connection only. APFS mount does not prove HID
    // dispatch. Count delivery separately, with synthetic input only.
    while (fgets(line,sizeof line,fp))
        if (strstr(line,"disk1s1 mount-complete volume ramdisk")) { n=1; break; }
    fclose(fp);
    return n;
#else
    while (fgets(line,sizeof line,fp)) if (strstr(line,"open by IOHIDEventDriver")) ++n;
    fclose(fp);
    return n>=2;
#endif
}
#ifdef A1_GPU
#include "mali.h"
#elif defined(A1_RGA)
#include "raster-panel.h"
#else
static void draw(uint32_t *dest,const uint32_t *src,int sw,int sh) {
    if (sw==target->w && sh==target->h) {
        memcpy(dest,src,sw*sh*4); return;
    }
    // memfd starts zeroed. Margins stay black for the lifetime of the buffers.
    for (int y=0;y<box.h;y++) {
        const uint32_t *row=src+sw*(y*sh/box.h);
        uint32_t *p=dest+(y+box.y)*target->w+box.x;
        for (int x=0;x<box.w;x++) p[x]=row[x*sw/box.w];
    }
}
#endif
static int geometry_test(void) {
#ifdef A1_GPU
    uint32_t a0[48]={0},a1[48]={0};
    struct area dirty=damage(a0,a1,8,6);
    check(!dirty.w && !dirty.h,"unchanged");
    a1[11]=1; a1[42]=2; a1[27]=3;
    dirty=damage(a0,a1,8,6);
    check(dirty.x==2 && dirty.y==1 && dirty.w==2 && dirty.h==5,"partial rows");
    a1[0]=a1[47]=4;
    dirty=damage(a0,a1,8,6);
    check(!dirty.x && !dirty.y && dirty.w==8 && dirty.h==6,"edges");
#endif
    struct area a=fit(480,800,1920,1080);
    check(a.w==648 && a.h==1080 && a.x==636 && !a.y,"portrait");
    a=fit(1280,720,480,800);
    check(a.w==480 && a.h==270 && !a.x && a.y==265,"landscape");
    check(axis_value(0,480)==0 && axis_value(479,480)==32767 &&
          axis_value(-5,480)==0 && axis_value(3,3)==32767,"axis");
    puts("geometry ok");
    return 0;
}
int main(int argc,char **argv) {
    if (argc==2 && !strcmp(argv[1],"check")) return geometry_test();
    check(argc==7,"MODE OUTPUT RAM QMP SERIAL SHAPE");
    live=!strcmp(argv[1],"touch");
    probe=!strcmp(argv[1],"probe");
#ifdef A1_FOCUS
    live=focus_mode=!strcmp(argv[1],"focus");
    probe=scripted=!strcmp(argv[1],"scripted");
    check(live || probe,"input mode");
#endif
    check(live || probe || !strcmp(argv[1],"view"),"mode");
    int wide=!strcmp(argv[6],"wide");
    check(wide || !strcmp(argv[6],"portrait"),"shape");
    int sw=wide?1280:480,sh=wide?720:800;
#ifdef A1_GPU
    check(!strcmp(argv[2],"DSI-1") || !strcmp(argv[2],"HDMI-A-1"),"output");
#elif defined(A1_RGA)
    check(!strcmp(argv[2],"DSI-1"),"RGA onboard panel");
#elif defined(A1_LOCAL)
    check(!wide && !strcmp(argv[2],"DSI-1"),"onboard panel");
#endif
    size_t bytes=(size_t)sw*sh*4;
    setvbuf(stdout,NULL,_IOLBF,0);
    struct sigaction sa={.sa_handler=stop};
    sigaction(SIGTERM,&sa,NULL); sigaction(SIGINT,&sa,NULL);
    struct stat st;
#ifdef A1_QUAD
    // The launcher passes a read-only duplicate of this VM's sealed memfd.
    int fd=7;
    int seals=fcntl(fd,F_GET_SEALS);
    check(!strcmp(argv[3],"fd7") && seals>=0 && (seals&F_SEAL_GROW) &&
          (seals&F_SEAL_SHRINK) && (fcntl(fd,F_GETFL)&O_ACCMODE)==O_RDONLY &&
          !fstat(fd,&st) && S_ISREG(st.st_mode) && !st.st_uid && !st.st_nlink &&
          st.st_size==4672LL*1024*1024,"sealed VM RAM");
#else
    int fd=open(argv[3],O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
#ifdef A1_BOOTVIEW
    check(!strcmp(argv[1],"view") && !wide && !strcmp(argv[2],"DSI-1"),"view only");
    check(fd>=0 && !fstat(fd,&st) && S_ISREG(st.st_mode) &&
#ifdef A1_MONTEREY_VIEW
          st.st_size==2816LL*1024*1024,"private Monterey RAM");
#else
          st.st_size==1792LL*1024*1024,"private RAM");
#endif
#else
    check(fd>=0 && !fstat(fd,&st) && S_ISREG(st.st_mode) &&
          st.st_size==(live||probe?1792LL:2304LL)*1024*1024,"private RAM");
#endif
#endif
    const uint32_t *fb=mmap(NULL,bytes,PROT_READ,MAP_SHARED,fd,OFF);
    check(fb!=MAP_FAILED,"map"); close(fd);
    struct wl_display *disp=wl_display_connect(NULL);
    check(disp!=NULL,"Wayland");
    struct wl_registry *r=wl_display_get_registry(disp);
    wl_registry_add_listener(r,&reg_cb,NULL);
    check(wl_display_roundtrip(disp)>=0 && comp && wm && shm && manager && present,"globals");
    for (unsigned i=0;i<count;i++) {
        heads[i].info=zxdg_output_manager_v1_get_xdg_output(manager,heads[i].wl);
        zxdg_output_v1_add_listener(heads[i].info,&info_cb,&heads[i]);
    }
    check(wl_display_roundtrip(disp)>=0,"outputs");
    for (unsigned i=0;i<count;i++) if (!strcmp(heads[i].name,argv[2])) target=&heads[i];
    check(target!=NULL,"requested output unavailable");
    int w=target->w,h=target->h;
    check(w>=100 && w<=4096 && h>=100 && h<=4096,"dimensions");
    box=fit(sw,sh,w,h);
    printf("output=%s size=%dx%d guest=%dx%d area=%d,%d,%d,%d mode=%s seat_touch=%d\n",
           target->name,w,h,sw,sh,box.x,box.y,box.w,box.h,argv[1],touch!=NULL);
#ifndef A1_GPU
    size_t span=(size_t)w*h*4;
    int mem=memfd_create("a1-window",MFD_CLOEXEC);
    check(mem>=0 && !ftruncate(mem,span*2),"memfd");
    unsigned char *view=mmap(NULL,span*2,PROT_READ|PROT_WRITE,MAP_SHARED,mem,0);
    check(view!=MAP_FAILED,"pixels");
    struct wl_shm_pool *pool=wl_shm_create_pool(shm,mem,span*2);
    struct wl_buffer *buffers[2];
    int busy[2]={0};
    for (int i=0;i<2;i++) {
        buffers[i]=wl_shm_pool_create_buffer(pool,i*span,w,h,4*w,WL_SHM_FORMAT_XRGB8888);
        wl_buffer_add_listener(buffers[i],&buf_cb,&busy[i]);
    }
    wl_shm_pool_destroy(pool); close(mem);
#endif
    uint32_t *snap=malloc(bytes),*last=calloc(1,bytes);
    check(snap && last,"snapshot");
#ifdef A1_GPU
    int first=1,step=0;
#else
    int first=1,next=0,step=0;
#endif
    int64_t redraw=0,action=0;
    struct xdg_surface *xs=NULL;
    struct xdg_toplevel *top=NULL;
    struct pollfd p={.fd=wl_display_get_fd(disp),.events=POLLIN};
#ifdef A1_BOOTVIEW
    int64_t until=ms()+16000;
#endif
    while (!done) {
        int64_t now=ms();
#ifdef A1_BOOTVIEW
        if (now>=until) break;
#endif
#ifdef A1_GPU
        if (now>=redraw && !pending) {
            redraw=now+(surface?16:100);
#else
        if (now>=redraw && !busy[next] && !pending) {
            redraw=now+100;
#endif
            memcpy(snap,fb,bytes);
            if (!surface) {
                size_t i=0;
                while (i<bytes/4 && !(snap[i]&0xffffff)) ++i;
                if (i<bytes/4) {
                    surface=wl_compositor_create_surface(comp);
                    xs=xdg_wm_base_get_xdg_surface(wm,surface);
                    xdg_surface_add_listener(xs,&surf_cb,NULL);
                    top=xdg_surface_get_toplevel(xs);
                    xdg_toplevel_add_listener(top,&top_cb,NULL);
                    xdg_toplevel_set_title(top,"Rockintosh | XNU");
                    xdg_toplevel_set_fullscreen(top,target->wl);
                    wl_surface_commit(surface);
                }
            }
            if (configured && (first || memcmp(last,snap,bytes))) {
                first=0;
#ifdef A1_GPU
                gpu_draw(disp,snap,last,sw,sh);
#else
                draw((void *)(view+span*next),snap,sw,sh);
#endif
                uint32_t *tmp=last;last=snap;snap=tmp;
                struct wp_presentation_feedback *f=wp_presentation_feedback(present,surface);
                wp_presentation_feedback_add_listener(f,&feedback,NULL);
#ifdef A1_GPU
                matched_this=0; pending=1; ++changes;
                gpu_swap();
#else
                matched_this=0; busy[next]=pending=1; ++changes;
                wl_surface_attach(surface,buffers[next],0,0);
                wl_surface_damage(surface,0,0,w,h);
                wl_surface_commit(surface);
                next^=1;
#endif
            }
        }
        if (matched && (live || probe) && now>=action) {
            action=now+500;
            if (!enabled && hid_ready(argv[5])) {
                check(connect_monitor(argv[4]),"private QMP");
                enabled=1;
#ifdef A1_USB_WAIT
                puts("root mounted, USB HID opened=2, monitor connected");
#elif defined(A1_LOCAL)
                puts("root mounted, monitor connected");
#else
                puts("tablet ready");
#endif
                action=now+2500;
            } else if (enabled && probe) {
#ifdef A1_FOCUS
                if (scripted_input(step++)) done=1;
                action=now+1100;
#else
                // Exercise the same mapping as Wayland. Never inject into Linux.
                if (step==0) begin_drag(1,box.x+box.w/4,box.y+box.h/4);
                if (step==1) move_to(box.x+box.w*3/4,box.y+box.h*3/4,-1);
                if (step==2) end_drag();
                if (step==5) done=1;
                ++step;
#endif
            }
        }
        check(wl_display_dispatch_pending(disp)>=0,"event queue");
        check(wl_display_flush(disp)>=0 || errno==EAGAIN,"flush");
#ifdef A1_GPU
        int64_t left=redraw-ms();
        int n=poll(&p,1,pending?30:left<=0?0:left>100?100:(int)left);
#else
        int n=poll(&p,1,20);
#endif
        if (n<0 && errno==EINTR) continue;
        check(n>=0 && !(p.revents&(POLLERR|POLLHUP|POLLNVAL)),"Weston link");
        if (n>0 && wl_display_dispatch(disp)<0) { if (!done) check(0,"dispatch"); }
    }
#if defined(A1_GPU) || defined(A1_RGA)
    for (int i=0;pending && i<12;i++) {
        if (wl_display_dispatch_pending(disp)<0) break;
        if (!pending) break;
        wl_display_flush(disp);
        if (poll(&p,1,25)>0 && wl_display_dispatch(disp)<0) break;
    }
#ifdef A1_GPU
    gpu_close();
#else
    raster_finish();
#endif
#endif
    end_drag();
#ifdef A1_FOCUS
    stop_keys();
    if (scripted) check(key_acks==2 && contacts==1 && acked==3,"incomplete input");
    printf("keyboard mode=%s acknowledged=%u active=%d\n",argv[1],key_acks,key_focus);
#endif
    printf("submitted=%u presented=%u matched=%u discarded=%u contacts=%u acknowledged=%u\n",
           changes,shown,matched,discarded,contacts,acked);
    if (top) { xdg_toplevel_destroy(top); xdg_surface_destroy(xs); wl_surface_destroy(surface); }
    wl_display_flush(disp); wl_display_disconnect(disp);
    if (qfd>=0) close(qfd);
    return !(shown && shown==matched && (!probe || acked==3));
}
#endif
