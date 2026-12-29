// SPDX-License-Identifier: MIT
// Two private dma-bufs. Never give the accelerator a guest RAM descriptor.
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>
#include <linux/dma-heap.h>
#include <linux/dma-buf.h>
#include <im2d.h>

struct plane {
    int fd;
    size_t bytes;
    uint8_t *mem;
    rga_buffer_t desc;
};
struct raster {
    struct plane src,dst;
    int nv12;
};
static void raster_require(int ok,const char *why) {
    if (!ok) { fprintf(stderr,"raster_error=%s\n",why); exit(2); }
}
static struct plane allocate_plane(int w,int h,int stride,int nv12) {
    const int fmt=nv12 ? RK_FORMAT_YCbCr_420_SP : RK_FORMAT_BGRA_8888;
    size_t size=(size_t)stride*h*(nv12?3:8)/2;
    struct dma_heap_allocation_data alloc={.len=size,.fd_flags=O_CLOEXEC|O_RDWR};
    int heap=open("/dev/dma_heap/system",O_RDWR|O_CLOEXEC|O_NOFOLLOW);
    raster_require(heap>=0 && ioctl(heap,DMA_HEAP_IOCTL_ALLOC,&alloc)==0,"heap");
    close(heap);
    int fd=alloc.fd;
    void *mem=mmap(NULL,size,PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);
    raster_require(mem!=MAP_FAILED,"mmap");
    return (struct plane){fd,size,mem,wrapbuffer_fd_t(fd,w,h,stride,h,fmt)};
}
static struct raster raster_create(int w,int h,int stride,int nv12) {
    int portrait=w==480 && h==800 && !nv12;
    raster_require((portrait || (w==1280 && h==720) || (w==1920 && h==1080)) &&
                   stride>=w && stride<=w+128 && stride%16==0,"geometry");
    struct raster r={.nv12=nv12};
    r.src=allocate_plane(w,h,stride,nv12);
    r.dst=allocate_plane(480,portrait?800:270,480,0);
    return r;
}
static void access_plane(struct plane *p,uint64_t flags) {
    struct dma_buf_sync sync={.flags=flags};
    int rc;
    do rc=ioctl(p->fd,DMA_BUF_IOCTL_SYNC,&sync);
    while (rc<0 && (errno==EINTR || errno==EAGAIN));
    raster_require(rc==0,"cache-sync");
}
static void raster_run(struct raster *r) {
    // Synchronous completion precedes the CPU read section.
    rga_buffer_t s=r->src.desc,d=r->dst.desc;
    IM_STATUS rc=r->nv12 ?
        imcvtcolor_t(s,d,RK_FORMAT_YCbCr_420_SP,RK_FORMAT_BGRA_8888,IM_YUV_TO_RGB_BT709_LIMIT,1) :
        imresize_t(s,d,0,0,INTER_LINEAR,1);
    if (rc!=IM_STATUS_SUCCESS) fprintf(stderr,"status=%d\n",rc);
    raster_require(rc==IM_STATUS_SUCCESS,"blit");
}
static void release_plane(struct plane *p) {
    raster_require(!munmap(p->mem,p->bytes) && !close(p->fd),"release");
}
static void raster_close(struct raster *r) {
    release_plane(&r->dst); release_plane(&r->src);
}
