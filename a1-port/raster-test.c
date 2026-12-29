// SPDX-License-Identifier: MIT
// Exercise 8 colors, both axes, padded rows and reuse of both dma-bufs.
#include "raster.h"
#include "raster-bars.h"
static void probe(int w,int h,int padding,int nv12) {
    struct raster r=raster_create(w,h,w+padding,nv12);
    int dh=r.dst.desc.height,peak=0;
    unsigned checked=0,bad=0;
    for (int k=0;k<8;k++) {
        fill(&r,k);
        raster_run(&r);
        access_plane(&r.dst,DMA_BUF_SYNC_START|DMA_BUF_SYNC_READ);
        for (int y=0;y<dh;y++) for (int x=0;x<480;x++) {
            // Exclude the filter footprint at patch transitions.
            if (x%60<3 || x%60>=57 || abs(y-dh/2)<3) continue;
            uint32_t got=((uint32_t *)r.dst.mem)[y*480+x];
            unsigned want=rgb[patch(x,y,480,dh,k)];
            int worst=0;
            for (int c=0;c<24;c+=8) {
                int delta=abs((int)((got>>c)&255)-(int)((want>>c)&255));
                if (delta>worst) worst=delta;
            }
            if (worst>peak) peak=worst;
            checked++;
            bad+=worst>(nv12?4:1);
        }
        access_plane(&r.dst,DMA_BUF_SYNC_END|DMA_BUF_SYNC_READ);
    }
    raster_close(&r);
    printf("input=%s size=%dx%d stride=%d output=480x%d frames=8 pixels=%u peak=%d bad=%u\n",
           nv12?"nv12":"xrgb",w,h,w+padding,dh,checked,peak,bad);
    raster_require(!bad,"patches");
}
int main(void) {
    probe(480,800,0,0);
    probe(1280,720,0,0);
    probe(1280,720,64,1);
    probe(1920,1080,0,1);
    return 0;
}
