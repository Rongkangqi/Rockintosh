// SPDX-License-Identifier: MIT
// Included only in the DSI launcher build. No device nodes or QMP here.
#include "menu_art.h"
static struct wl_keyboard *keys;
static struct wl_pointer *mouse;
static struct wl_touch *touch;
static int interactive,keyboard_here,pointer_here,pointer_row=-1,click=-1;
static int32_t finger;
static int tap=-1,choice,visible=-1,action=-1;
static int ready(void) { return !done && action<0 && matched && !pending && visible==choice; }
static void map_fd(void *d,struct wl_keyboard *k,uint32_t fmt,int32_t fd,uint32_t n) { close(fd); }
static void enter(void *d,struct wl_keyboard *k,uint32_t sn,struct wl_surface *s,struct wl_array *a) {
    keyboard_here=surface && surface==s;
}
static void leave(void *d,struct wl_keyboard *k,uint32_t sn,struct wl_surface *s) {
    keyboard_here=0; tap=click=-1;
}
static void key(void *d,struct wl_keyboard *k,uint32_t sn,uint32_t ts,uint32_t code,uint32_t state) {
    if (!keyboard_here || state!=WL_KEYBOARD_KEY_STATE_PRESSED || !ready()) return;
#ifdef A1_CYCLE
    manual=1;
#endif
    tap=click=-1;
    switch (code) {
    case 1: case 158: action=2; break;
    case 115: case 103: choice=(choice+2)%3; break;
    case 114: case 108: choice=(choice+1)%3; break;
    case 139: case 28: case 96: action=choice; break;
    }
}
static void mods(void *d,struct wl_keyboard *k,uint32_t sn,uint32_t dep,uint32_t lock,
                 uint32_t latched,uint32_t group) {}
static void repeat(void *d,struct wl_keyboard *k,int32_t rate,int32_t delay) {}
static const struct wl_keyboard_listener kb={map_fd,enter,leave,key,mods,repeat};
static int row(wl_fixed_t x,wl_fixed_t y) { return hit_row(wl_fixed_to_int(x),wl_fixed_to_int(y)); }
static void p_enter(void *d,struct wl_pointer *p,uint32_t sn,struct wl_surface *s,wl_fixed_t x,wl_fixed_t y) {
    pointer_here=surface && s==surface;
    click=-1; pointer_row=row(x,y);
}
static void p_leave(void *d,struct wl_pointer *p,uint32_t sn,struct wl_surface *s) {
    pointer_here=0; click=-1;
}
static void p_move(void *d,struct wl_pointer *p,uint32_t ts,wl_fixed_t x,wl_fixed_t y) {
    pointer_row=row(x,y);
    if (click!=pointer_row) click=-1;
}
static void p_button(void *d,struct wl_pointer *p,uint32_t sn,uint32_t ts,uint32_t button,uint32_t state) {
    if (!pointer_here || !ready() || button!=0x110) return;
#ifdef A1_CYCLE
    manual=1;
#endif
    if (state==WL_POINTER_BUTTON_STATE_PRESSED) { tap=-1; click=pointer_row; }
    else if (state==WL_POINTER_BUTTON_STATE_RELEASED) {
        if (click>=0 && click==pointer_row) action=click;
        click=-1;
    }
}
static void axis(void *d,struct wl_pointer *p,uint32_t ts,uint32_t a,wl_fixed_t v) {}
static void frame(void *d,struct wl_pointer *p) {}
static void source(void *d,struct wl_pointer *p,uint32_t s) {}
static void axis_stop(void *d,struct wl_pointer *p,uint32_t ts,uint32_t a) {}
static void discrete(void *d,struct wl_pointer *p,uint32_t a,int32_t v) {}
static const struct wl_pointer_listener ptr={
    .enter=p_enter,.leave=p_leave,.motion=p_move,.button=p_button,.axis=axis,.frame=frame,
    .axis_source=source,.axis_stop=axis_stop,.axis_discrete=discrete
};
static void down(void *d,struct wl_touch *t,uint32_t sn,uint32_t ts,struct wl_surface *s,
                 int32_t id,wl_fixed_t x,wl_fixed_t y) {
    if (!ready() || s!=surface || tap>=0) { tap=-1; return; }
#ifdef A1_CYCLE
    manual=1;
#endif
    click=-1; tap=row(x,y); finger=id;
}
static void up(void *d,struct wl_touch *t,uint32_t sn,uint32_t ts,int32_t id) {
    if (ready() && tap>=0 && id==finger) action=tap;
    tap=-1;
}
static void move(void *d,struct wl_touch *t,uint32_t ts,int32_t id,wl_fixed_t x,wl_fixed_t y) {
    if (id==finger && row(x,y)!=tap) tap=-1;
}
static void t_frame(void *d,struct wl_touch *t) {}
static void cancel(void *d,struct wl_touch *t) { tap=-1; }
static const struct wl_touch_listener tc={.down=down,.up=up,.motion=move,.frame=t_frame,.cancel=cancel};
static void caps(void *d,struct wl_seat *seat,uint32_t f) {
    if (!interactive) return;
    if (f&WL_SEAT_CAPABILITY_KEYBOARD) {
        if (!keys) {
            keys=wl_seat_get_keyboard(seat);
            check(keys && !wl_keyboard_add_listener(keys,&kb,NULL),"keyboard");
        }
    } else if (keys) {
        keyboard_here=0; wl_keyboard_release(keys); keys=NULL;
    }
    if (f&WL_SEAT_CAPABILITY_POINTER) {
        if (!mouse) {
            mouse=wl_seat_get_pointer(seat);
            check(mouse && !wl_pointer_add_listener(mouse,&ptr,NULL),"pointer");
        }
    } else if (mouse) {
        pointer_here=0; click=-1; wl_pointer_release(mouse); mouse=NULL;
    }
    if (f&WL_SEAT_CAPABILITY_TOUCH) {
        if (!touch) {
            touch=wl_seat_get_touch(seat);
            check(touch && !wl_touch_add_listener(touch,&tc,NULL),"touch");
        }
    } else if (touch) {
        tap=-1; wl_touch_release(touch); touch=NULL;
    }
}
// Drive only private callbacks, never the compositor or the host input queue.
static void simulate(int step,int tour) {
    if (!step) {
        check(hit_row(26,337)==0 && hit_row(454,388)<0 && hit_row(26,429)<0 &&
              hit_row(80,636)==2 && hit_row(80,637)<0,"row bounds");
        enter(NULL,NULL,0,NULL,NULL);
        key(NULL,NULL,0,0,139,1);
        enter(NULL,NULL,0,surface,NULL);
        leave(NULL,NULL,0,surface);
        key(NULL,NULL,0,0,139,1);
        wl_fixed_t x=wl_fixed_from_int(100),y=wl_fixed_from_int(382);
        p_enter(NULL,NULL,0,surface,x,y);
        p_button(NULL,NULL,0,0,0x110,1);
        p_move(NULL,NULL,0,x,0);
        p_button(NULL,NULL,0,0,0x110,0);
        down(NULL,NULL,0,0,surface,7,x,y);
        cancel(NULL,NULL);
        up(NULL,NULL,0,0,7);
        enter(NULL,NULL,0,surface,NULL);
        key(NULL,NULL,0,0,139,0);
        check(action<0 && choice==0,"input guards");
        key(NULL,NULL,0,0,114,1);
        check(choice==1,"volume down");
    } else if (tour && step==1) {
        key(NULL,NULL,0,0,108,1);
        check(choice==2,"keyboard down");
    } else {
        key(NULL,NULL,0,0,tour?158:139,1);
        check(action==(tour?2:1),"activation");
    }
}

int main(int argc,char **argv) {
    check(argc==2,"mode");
    setbuf(stdout,NULL);
    interactive=!strcmp(argv[1],"choose");
#ifdef A1_CYCLE
#ifdef A1_MONTEREY_MENU
    if (!strcmp(argv[1],"restore")) auto_action=0;
#endif
    if (!strcmp(argv[1],"selftest")) auto_action=1;
    if (!strcmp(argv[1],"fallback")) auto_action=2;
    if (auto_action>=0) { interactive=1; choice=auto_action; }
#endif
    int demo=!strcmp(argv[1],"demo"),tour=!strcmp(argv[1],"tour");
    int view=interactive || demo || tour?SELECT:!strcmp(argv[1],"prepare")?PREPARE:
             !strcmp(argv[1],"passed")?TEST_OK:!strcmp(argv[1],"ended")?SESSION_END:
             !strcmp(argv[1],"failed")?SESSION_ERROR:-1;
    check(view>=0,"mode");
    signal(SIGTERM,stop); signal(SIGINT,stop); signal(SIGHUP,stop);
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
    for (unsigned i=0;i<count;i++) if (!strcmp(heads[i].name,"DSI-1")) target=&heads[i];
    check(target && target->w==MENU_W && target->h==MENU_H,"DSI dimensions");
    int mem=memfd_create("a1-menu",MFD_CLOEXEC);
    check(mem>=0 && !ftruncate(mem,FRAME*2),"memfd");
    unsigned char *pixels=mmap(NULL,FRAME*2,PROT_READ|PROT_WRITE,MAP_SHARED,mem,0);
    check(pixels!=MAP_FAILED,"pixels");
    struct wl_shm_pool *pool=wl_shm_create_pool(shm,mem,FRAME*2);
    struct wl_buffer *buffers[2];
    int busy[2]={0};
    for (int i=0;i<2;i++) {
        buffers[i]=wl_shm_pool_create_buffer(pool,i*FRAME,MENU_W,MENU_H,STRIDE,WL_SHM_FORMAT_XRGB8888);
        wl_buffer_add_listener(buffers[i],&buf_cb,&busy[i]);
    }
    wl_shm_pool_destroy(pool); close(mem);
    surface=wl_compositor_create_surface(comp);
    struct xdg_surface *xs=xdg_wm_base_get_xdg_surface(wm,surface);
    xdg_surface_add_listener(xs,&surf_cb,NULL);
    struct xdg_toplevel *top=xdg_surface_get_toplevel(xs);
    xdg_toplevel_add_listener(top,&top_cb,NULL);
    xdg_toplevel_set_title(top,"Rockintosh");
    xdg_toplevel_set_fullscreen(top,target->wl);
    wl_surface_commit(surface);
    int step=0,preview=demo || tour,complete=0;
#ifdef A1_CYCLE
    int automatic=0,painted=-1;
    int64_t touched=0;
    if (auto_action>=0) preview=1;
#endif
    int64_t start=ms(),after=0;
    struct pollfd p={.fd=wl_display_get_fd(disp),.events=POLLIN};
    while (!done) {
        check(wl_display_dispatch_pending(disp)>=0,"dispatch");
        if (done || action>=0) break;
        if (matched && !after) after=ms();
        check(after || ms()-start<9000,"presentation timeout");
#ifdef A1_CYCLE
        if (auto_action>=0 && after) {
            if (manual && !touched) touched=ms();
            int64_t elapsed=ms()-(manual?touched:after);
            int left=(manual?45:12)-(int)(elapsed/1000);
            if (left<=0 && ready()) {
                action=manual?2:auto_action;
                automatic=1;
                break;
            }
            seconds_left=left>0?left:1;
            if (painted!=seconds_left && !pending) visible=-1;
        }
#endif
        if (after && view>=TEST_OK && ms()-after>=3800) { complete=1; break; }
        if ((tour || demo) && ready() && ms()-after>=(step+1)*1100) simulate(step++,tour);
        if (action>=0) break;
        if (!pending && shown && !matched_this) check(0,"wrong output");
        if (!pending && discarded) check(0,"discarded frame");
        if (configured && !pending && visible!=choice && (!busy[0] || !busy[1])) {
            int i=busy[0];
            cairo_surface_t *s=cairo_image_surface_create_for_data(pixels+i*FRAME,CAIRO_FORMAT_RGB24,
                                                                    MENU_W,MENU_H,STRIDE);
            menu_art(s,view,choice);
#ifdef A1_CYCLE
            painted=seconds_left;
#endif
            if (preview) {
                check(cairo_surface_write_to_png(s,"launcher.png")==CAIRO_STATUS_SUCCESS,"preview");
                preview=0;
            }
            cairo_surface_destroy(s);
            struct wp_presentation_feedback *f=wp_presentation_feedback(present,surface);
            wp_presentation_feedback_add_listener(f,&feedback,NULL);
            matched_this=0; busy[i]=pending=1; visible=choice;
            wl_surface_attach(surface,buffers[i],0,0);
            wl_surface_damage(surface,0,0,MENU_W,MENU_H);
            wl_surface_commit(surface);
        }
        check(wl_display_flush(disp)>=0 || errno==EAGAIN,"flush");
        int events=poll(&p,1,40);
        if (events<0 && errno==EINTR) continue;
        check(events>=0 && (!events || wl_display_dispatch(disp)>=0),"display");
    }
    wl_display_disconnect(disp);
    munmap(pixels,FRAME*2);
    check(matched && matched==shown && !discarded,"presentation");
#ifdef A1_CYCLE
    if (auto_action>=0)
        printf("countdown=12 touched=%d expired=%d elapsed_ms=%lld\n",
               manual,automatic,(long long)(ms()-after));
#endif
    printf("menu mode=%s shown=%u matched=%u dropped=%u action=%d\n",argv[1],shown,matched,discarded,action);
    if (view==SELECT) return !done && action>=0?10+action:2;
    return view==PREPARE || complete?0:2;
}
