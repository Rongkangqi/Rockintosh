// SPDX-License-Identifier: MIT
// A1 RK628 input preflight. No S_FMT, S_EDID, buffer allocation or STREAMON.
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/ioctl.h>
#include <linux/videodev2.h>
#include <linux/v4l2-subdev.h>

static int ctl(int fd,unsigned long op,void *arg) {
    int rc;
    do rc=ioctl(fd,op,arg); while (rc<0 && errno==EINTR);
    return rc;
}
static void require(int value,const char *name) {
    if (!value) { fprintf(stderr,"failed=%s\n",name); exit(2); }
}
static int power(int fd) {
    struct v4l2_control c={.id=V4L2_CID_DV_RX_POWER_PRESENT};
    require(!ctl(fd,VIDIOC_G_CTRL,&c),"rx-power");
    return !!(c.value&1);
}
static int identity(const char *path,const char *expected) {
    FILE *f=fopen(path,"r");
    char name[96];
    if (!f) return 0;
    int same=fgets(name,sizeof name,f) && !strcmp(name,expected);
    fclose(f);
    return same;
}
static void caps(int sub) {
    unsigned char buf[256]={0};
    struct v4l2_edid ed={.pad=0,.blocks=2,.edid=buf};
    require(!ctl(sub,VIDIOC_SUBDEV_G_EDID,&ed) && ed.blocks==2,"get-edid");
    require(!memcmp(buf,"\x00\xff\xff\xff\xff\xff\xff\x00",8) && buf[126]==1,"base-edid");
    for (int i=0;i<2;i++) {
        unsigned sum=0;
        for (int j=0;j<128;j++) sum+=buf[128*i+j];
        require(!(sum&255),"block-sum");
    }
    unsigned w=buf[56]+((buf[58]&240)<<4),h=buf[59]+((buf[61]&240)<<4);
    require((buf[54]||buf[55]) && w && h,"first-timing");
    const uint8_t *p=buf+128;
    require(p[0]==2 && p[2]>=4 && p[2]<=127,"cta");
    int vics=0,audio=0,v4=0,v16=0;
    for (int i=4;i<p[2];) {
        unsigned tag=p[i]>>5,n=p[i]&31;
        require(i+1+n<=p[2],"cta-length");
        if (tag==1) audio+=n/3;
        if (tag==2) {
            vics+=n;
            for (unsigned j=1;j<=n;j++) {
                if ((p[i+j]&127)==4) v4=1;
                if ((p[i+j]&127)==16) v16=1;
            }
        }
        i+=n+1;
    }
    printf("edid_blocks=2 checksums=2 first_dtd=%ux%u pixel_khz=%u cta_video=%d cta_audio=%d\n",
           w,h,(buf[54]+256*buf[55])*10u,vics,audio);
    printf("cta_vic4=%d cta_vic16=%d\n",v4,v16);
}
static struct v4l2_dv_timings timings(int sub) {
    struct v4l2_dv_timings t={0};
    if (ctl(sub,VIDIOC_SUBDEV_QUERY_DV_TIMINGS,&t)<0) {
        require(errno==ENOLINK || errno==ENOLCK || errno==ERANGE || errno==ENODATA,"query");
        memset(&t,0,sizeof t);
    }
    require(t.type==V4L2_DV_BT_656_1120,"standard");
    return t;
}
static void active(int video,struct v4l2_format *f) {
    memset(f,0,sizeof *f);
    f->type=V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;
    require(!ctl(video,VIDIOC_G_FMT,f),"active-format");
}
static int trial(int video,unsigned width,unsigned height) {
    struct v4l2_format f={.type=V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE};
    struct v4l2_pix_format_mplane *p=&f.fmt.pix_mp;
    p->width=width;
    p->height=height;
    p->field=V4L2_FIELD_NONE;
    p->pixelformat=V4L2_PIX_FMT_NV12;
    require(!ctl(video,VIDIOC_TRY_FMT,&f),"try-format");
    printf("try_nv12=%ux%u returned=%ux%u nv12=%d planes=%u stride=%u bytes=%u\n",
           width,height,p->width,p->height,p->pixelformat==V4L2_PIX_FMT_NV12,
           p->num_planes,p->plane_fmt[0].bytesperline,p->plane_fmt[0].sizeimage);
    return p->width==width && p->height==height && p->pixelformat==V4L2_PIX_FMT_NV12 &&
        p->num_planes==1 && p->plane_fmt[0].bytesperline>=width &&
        p->plane_fmt[0].sizeimage>=((uint64_t)p->plane_fmt[0].bytesperline*height*3/2);
}
int main(void) {
    require(identity("/sys/class/video4linux/v4l-subdev2/name","m00_b_rk628-csi 9-0051\n") &&
            identity("/sys/class/video4linux/video0/name","stream_cif_mipi_id0\n"),"topology");
    int sub=open("/dev/v4l-subdev2",O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    int video=open("/dev/video0",O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    require(sub>=0 && video>=0,"devices");
    int a=power(sub);
    if (!a) caps(sub); // Skip the EDID access window when a source is attached.
    struct v4l2_dv_timings t=timings(sub);
    struct v4l2_format before,after;
    active(video,&before);
    printf("power=%d query=%ux%u pixel_hz=%llu interlaced=%u\n",a,t.bt.width,t.bt.height,
           (unsigned long long)t.bt.pixelclock,t.bt.interlaced);
    int small=trial(video,1280,720);
    int full=trial(video,1920,1080);
    usleep(300000);
    struct v4l2_dv_timings again=timings(sub);
    int b=power(sub);
    active(video,&after);
    require(!memcmp(&before.fmt.pix_mp,&after.fmt.pix_mp,sizeof before.fmt.pix_mp),"format-changed");
    int stable=!memcmp(&t.bt,&again.bt,sizeof t.bt);
    int locked=a && b && stable && !t.bt.interlaced && t.bt.pixelclock>0;
    int hd=locked && small && t.bt.width==1280 && t.bt.height==720;
    int fhd=locked && full && t.bt.width==1920 && t.bt.height==1080;
    printf("power_again=%d stable=%d active_unchanged=1 candidate_720p=%d candidate_1080p=%d\n",b,stable,hd,fhd);
    close(video); close(sub);
    return (hd || fhd)?0:3;
}
