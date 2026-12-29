// SPDX-License-Identifier: MIT
// Read-only RK628 link and video node queries.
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
