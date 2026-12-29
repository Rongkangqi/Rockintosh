// SPDX-License-Identifier: MIT
// Optional local view of one already configured RK628 link. No S_FMT,
// EDID writes, recording, audio, guest RAM, monitor or network connection.
#include <linux/videodev2.h>
#include <linux/v4l2-subdev.h>
#include <sys/resource.h>
#include "raster.h"
#include "raster-bars.h"
#include "rx-common.h"

enum { W=480,H=800,ROWS=270,TOP=265,FRAME=W*H*4,SLOTS=4 };
static int sub=-1,video=-1;
static int sw,sh,stride;
static uint8_t *slot[SLOTS];
static size_t length[SLOTS];
static unsigned nbuf;
static enum v4l2_buf_type type=V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;
static struct v4l2_dv_timings initial;

static int valid_layout(const struct v4l2_pix_format_mplane *p,int w,int h) {
    unsigned pitch=p->plane_fmt[0].bytesperline;
    return ((w==1280 && h==720) || (w==1920 && h==1080)) &&
        p->width==(unsigned)w && p->height==(unsigned)h && p->num_planes==1 &&
        p->pixelformat==V4L2_PIX_FMT_NV12 && p->field==V4L2_FIELD_NONE &&
        pitch>=p->width && pitch<=p->width+128 && pitch%16==0 &&
        p->plane_fmt[0].sizeimage>=pitch*p->height*3/2 &&
        p->plane_fmt[0].sizeimage<=8*1024*1024 &&
        (p->quantization==V4L2_QUANTIZATION_LIM_RANGE ||
         p->quantization==V4L2_QUANTIZATION_DEFAULT) &&
        (p->ycbcr_enc==V4L2_YCBCR_ENC_709 ||
         (p->ycbcr_enc==V4L2_YCBCR_ENC_DEFAULT &&
          (p->colorspace==V4L2_COLORSPACE_DEFAULT || p->colorspace==V4L2_COLORSPACE_REC709)));
}
static int payload_ok(const struct v4l2_buffer *b,unsigned slots,const size_t *capacity,
                      size_t bytes) {
    const struct v4l2_plane *p=b->m.planes;
    return b->index<slots && b->length==1 && p && bytes &&
        !(b->flags&(V4L2_BUF_FLAG_ERROR|V4L2_BUF_FLAG_LAST)) &&
        p->bytesused<=capacity[b->index] && p->data_offset<=p->bytesused &&
        p->bytesused-p->data_offset>=bytes;
}
static int check_rx(void) {
    enum { NEED=1344*720*3/2 };
    struct v4l2_pix_format_mplane f={
        .width=1280,.height=720,.pixelformat=V4L2_PIX_FMT_NV12,
        .field=V4L2_FIELD_NONE,.num_planes=1,
        .plane_fmt={{.bytesperline=1344,.sizeimage=NEED}}
    };
    check(valid_layout(&f,1280,720) && !valid_layout(&f,1920,1080),"resolution");
    f.plane_fmt[0].bytesperline=1281;
    check(!valid_layout(&f,1280,720),"bad stride");
    f.plane_fmt[0].bytesperline=1344;
    f.plane_fmt[0].sizeimage=NEED-1;
    check(!valid_layout(&f,1280,720),"short format");
    f.plane_fmt[0].sizeimage=NEED;
    f.quantization=V4L2_QUANTIZATION_FULL_RANGE;
    check(!valid_layout(&f,1280,720),"full range");
    f.quantization=V4L2_QUANTIZATION_LIM_RANGE;
    f.ycbcr_enc=V4L2_YCBCR_ENC_601;
    check(!valid_layout(&f,1280,720),"matrix");
    f.ycbcr_enc=V4L2_YCBCR_ENC_709;
    check(valid_layout(&f,1280,720),"BT709");
    const size_t capacity[]={NEED+64};
    struct v4l2_plane plane={.bytesused=NEED+64,.data_offset=64};
    struct v4l2_buffer b={.length=1,.m.planes=&plane};
    check(payload_ok(&b,1,capacity,NEED),"offset");
    plane.bytesused--;
    check(!payload_ok(&b,1,capacity,NEED),"short payload");
    plane.bytesused+=2;
    check(!payload_ok(&b,1,capacity,NEED),"overrun");
    plane.bytesused--; plane.data_offset=UINT32_MAX;
    check(!payload_ok(&b,1,capacity,NEED),"offset overflow");
    plane.data_offset=64; b.index=1;
    check(!payload_ok(&b,1,capacity,NEED),"index");
    b.index=0; b.flags=V4L2_BUF_FLAG_ERROR;
    check(!payload_ok(&b,1,capacity,NEED),"error frame");
    b.flags=V4L2_BUF_FLAG_LAST;
    check(!payload_ok(&b,1,capacity,NEED),"last frame");
    b.flags=0; b.length=2;
    check(!payload_ok(&b,1,capacity,NEED),"plane count");
    puts("layout=7 payload=8 stream=0");
    return 0;
}

static int ready(int capture) {
    require(identity("/sys/class/video4linux/v4l-subdev2/name","m00_b_rk628-csi 9-0051\n") &&
            identity("/sys/class/video4linux/video0/name","stream_cif_mipi_id0\n"),"topology");
    sub=open("/dev/v4l-subdev2",O_RDONLY|O_NOFOLLOW|O_CLOEXEC);
    require(sub>=0,"receiver");
    if (!power(sub)) { puts("input=absent power=0 stream=0"); return 0; }
    initial=timings(sub);
    usleep(300000);
    struct v4l2_dv_timings now=timings(sub);
    sw=initial.bt.width; sh=initial.bt.height;
    if (!power(sub) || memcmp(&initial.bt,&now.bt,sizeof now.bt) || initial.bt.interlaced ||
        !initial.bt.pixelclock || !((sw==1280 && sh==720) || (sw==1920 && sh==1080))) {
        puts("input=unstable-or-unsupported stream=0");
        return 0;
    }
    video=open("/dev/video0",(capture?O_RDWR:O_RDONLY)|O_NONBLOCK|O_NOFOLLOW|O_CLOEXEC);
    require(video>=0,"video");
    struct v4l2_format f;
    active(video,&f);
    struct v4l2_pix_format_mplane *p=&f.fmt.pix_mp;
    if (!valid_layout(p,sw,sh)) {
        puts("input=active-format-unsupported stream=0");
        return 0;
    }
    stride=p->plane_fmt[0].bytesperline;
    printf("input=candidate size=%dx%d stride=%d stream=0\n",sw,sh,stride);
    return 1;
}
static struct v4l2_buffer packet(struct v4l2_plane *plane,unsigned i) {
    memset(plane,0,sizeof *plane);
    return (struct v4l2_buffer){.type=type,.memory=V4L2_MEMORY_MMAP,
        .length=1,.m.planes=plane,.index=i};
}
static void stream_start(void) {
    struct v4l2_requestbuffers req={.count=SLOTS,.type=type,.memory=V4L2_MEMORY_MMAP};
    require(!ctl(video,VIDIOC_REQBUFS,&req) && req.count>=2 && req.count<=SLOTS,"buffers");
    nbuf=req.count;
    for (unsigned i=0;i<nbuf;i++) {
        struct v4l2_plane plane;
        struct v4l2_buffer b=packet(&plane,i);
        require(!ctl(video,VIDIOC_QUERYBUF,&b) && b.length==1 &&
                plane.length>=(unsigned)(stride*sh*3/2) && plane.length<=8*1024*1024,"plane");
        length[i]=plane.length;
        slot[i]=mmap(NULL,plane.length,PROT_READ|PROT_WRITE,MAP_SHARED,video,plane.m.mem_offset);
        require(slot[i]!=MAP_FAILED && !ctl(video,VIDIOC_QBUF,&b),"enqueue");
    }
    require(power(sub) && !ctl(video,VIDIOC_STREAMON,&type),"stream-on");
}
static int copy_frame(struct raster *engine) {
    struct v4l2_plane plane;
    struct v4l2_buffer b=packet(&plane,0);
    if (ctl(video,VIDIOC_DQBUF,&b)<0) {
        if (errno==EAGAIN) return 0;
        require(0,"dequeue");
    }
    require(payload_ok(&b,nbuf,length,engine->src.bytes),"invalid-frame");
    struct v4l2_dv_timings now=timings(sub);
    require(power(sub) && !memcmp(&initial.bt,&now.bt,sizeof now.bt),"input-changed");
    access_plane(&engine->src,DMA_BUF_SYNC_START|DMA_BUF_SYNC_WRITE);
    memcpy(engine->src.mem,slot[b.index]+plane.data_offset,engine->src.bytes);
    access_plane(&engine->src,DMA_BUF_SYNC_END|DMA_BUF_SYNC_WRITE);
    require(!ctl(video,VIDIOC_QBUF,&b),"requeue");
    return 1;
}
static void stream_end(void) {
    require(!ctl(video,VIDIOC_STREAMOFF,&type),"stream-off");
    for (unsigned i=0;i<nbuf;i++) munmap(slot[i],length[i]);
    close(video); close(sub);
}
static void pattern_check(const uint32_t *dst,unsigned k) {
    // Compare interior points and both margins in the actual wl_shm buffer.
    for (int y=0;y<H;y++) for (int x=0;x<W;x++) {
        uint32_t value=dst[y*W+x]&0xffffff;
        if (y<TOP || y>=TOP+ROWS) { check(!value,"margin"); continue; }
        if (x%60<3 || x%60>=57 || abs(y-TOP-ROWS/2)<3) continue;
        unsigned want=rgb[patch(x,y-TOP,W,ROWS,k)];
        for (int c=0;c<24;c+=8)
            check(abs((int)((value>>c)&255)-(int)((want>>c)&255))<=4,"color");
    }
}

int main(int argc,char **argv) {
    struct rlimit none={0,0};
    check(!setrlimit(RLIMIT_CORE,&none),"core limit");
    check(argc==2,"check, test720, test1080, probe or live");
    if (!strcmp(argv[1],"check")) return check_rx();
    setbuf(stdout,NULL);
    signal(SIGTERM,stop); signal(SIGINT,stop); signal(SIGHUP,stop);
    int live=!strcmp(argv[1],"live");
    if (!strcmp(argv[1],"test720")) { sw=1280; sh=720; stride=1344; }
    else if (!strcmp(argv[1],"test1080")) { sw=1920; sh=1080; stride=1920; }
    else {
        check(live || !strcmp(argv[1],"probe"),"mode");
        if (!ready(live)) return 3;
        if (!live) return 0;
    }
    struct raster engine=raster_create(sw,sh,stride,1);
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
    check(target && target->w==W && target->h==H,"DSI dimensions");
    int mem=memfd_create("a1-preview",MFD_CLOEXEC);
    check(mem>=0 && !ftruncate(mem,FRAME*2),"memfd");
    unsigned char *pixels=mmap(NULL,FRAME*2,PROT_READ|PROT_WRITE,MAP_SHARED,mem,0);
    check(pixels!=MAP_FAILED,"pixels");
    struct wl_shm_pool *pool=wl_shm_create_pool(shm,mem,FRAME*2);
    struct wl_buffer *buffers[2];
    int busy[2]={0};
    for (int i=0;i<2;i++) {
        buffers[i]=wl_shm_pool_create_buffer(pool,i*FRAME,W,H,4*W,WL_SHM_FORMAT_XRGB8888);
        wl_buffer_add_listener(buffers[i],&buf_cb,&busy[i]);
    }
    wl_shm_pool_destroy(pool); close(mem);
    surface=wl_compositor_create_surface(comp);
    struct xdg_surface *xs=xdg_wm_base_get_xdg_surface(wm,surface);
    xdg_surface_add_listener(xs,&surf_cb,NULL);
    struct xdg_toplevel *top=xdg_surface_get_toplevel(xs);
    xdg_toplevel_add_listener(top,&top_cb,NULL);
    xdg_toplevel_set_title(top,"Rockintosh | Input");
    xdg_toplevel_set_fullscreen(top,target->wl);
    wl_surface_commit(surface);
    struct pollfd p[2]={{.fd=wl_display_get_fd(disp),.events=POLLIN},{.fd=video}};
    unsigned sent=0,limit=live?300:8;
    int64_t until=ms()+(live?10000:5000),next=0;
    if (live) stream_start();
    while (!done && matched<limit && ms()<until) {
        check(wl_display_dispatch_pending(disp)>=0,"pending");
        check(wl_display_flush(disp)>=0 || errno==EAGAIN,"flush");
        unsigned i=sent%2;
        int request=configured && !pending && !busy[i] && sent<limit && ms()>=next;
        p[1].events=request?POLLIN:0;
        int rc=poll(p,live && request?2:1,16);
        if (rc<0 && errno==EINTR) continue;
        check(rc>=0 && !(p[0].revents&(POLLERR|POLLHUP|POLLNVAL)),"display");
        if (p[0].revents&POLLIN) check(wl_display_dispatch(disp)>=0,"dispatch");
        if (done || !request) continue;
        if (live) {
            check(!(p[1].revents&(POLLERR|POLLHUP|POLLNVAL)),"video");
            if (!(p[1].revents&POLLIN) || !copy_frame(&engine)) continue;
        } else fill(&engine,sent);
        raster_run(&engine);
        uint32_t *dst=(uint32_t *)(pixels+i*FRAME);
        access_plane(&engine.dst,DMA_BUF_SYNC_START|DMA_BUF_SYNC_READ);
        memcpy(dst+TOP*W,engine.dst.mem,engine.dst.bytes);
        access_plane(&engine.dst,DMA_BUF_SYNC_END|DMA_BUF_SYNC_READ);
        if (!live) pattern_check(dst,sent);
        struct wp_presentation_feedback *f=wp_presentation_feedback(present,surface);
        wp_presentation_feedback_add_listener(f,&feedback,NULL);
        matched_this=0; busy[i]=pending=1;
        wl_surface_attach(surface,buffers[i],0,0);
        wl_surface_damage(surface,0,0,W,H);
        wl_surface_commit(surface);
        sent++;
        next=ms()+(live?0:160);
    }
    if (live) stream_end();
    raster_close(&engine);
    wl_display_disconnect(disp);
    munmap(pixels,FRAME*2);
    printf("source=%s size=%dx%d stride=%d submitted=%u presented=%u matched=%u discarded=%u pending=%d\n",
           live?"rk628":"pattern",sw,sh,stride,sent,shown,matched,discarded,pending);
    return !(sent && matched && matched==shown &&
             (live || (!discarded && !pending && sent==limit && matched==limit)));
}
