// SPDX-License-Identifier: MIT
// CPU validation runs only during the synthetic-input diagnostic.
#include <dirent.h>
#include "raster.h"

static struct raster engine;
static uint64_t flat_pixels,edges,margins,lit;
static unsigned blits,verified;
static int rga_open(void) {
    DIR *d=opendir("/proc/self/fd");
    struct dirent *item;
    int ok=0;
    if (!d) return 0;
    while ((item=readdir(d))) {
        char path[32];
        ssize_t n=readlinkat(dirfd(d),item->d_name,path,sizeof path);
        if (n==8 && !memcmp(path,"/dev/rga",8)) { ok=1; break; }
    }
    closedir(d);
    return ok;
}
static void check_blit(const uint32_t *dest,const uint32_t *src,int sw,int sh) {
    unsigned bad=0;
    for (int y=0;y<800;y++) for (int x=0;x<480;x++) {
        uint32_t actual=dest[y*480+x]&0xffffff;
        if (y<box.y || y>=box.y+box.h) {
            margins++;
            bad+=actual!=0;
            continue;
        }
        lit+=actual!=0;
        int sx=x*sw/480,sy=(y-box.y)*sh/box.h;
        uint32_t expected=src[sy*sw+sx]&0xffffff;
        // Only compare points with a uniform neighborhood for scaled images.
        // The hardware's filter and sample phase differ from nearest neighbor.
        if (sw!=480) {
            int flat=1;
            for (int j=sy-3;j<=sy+5 && j<sh && flat;j++) if (j>=0)
                for (int i=sx-3;i<=sx+5 && i<sw;i++) if (i>=0 &&
                    (src[j*sw+i]&0xffffff)!=expected) { flat=0; break; }
            if (!flat) { edges++; continue; }
        }
        flat_pixels++;
        bad+=actual!=expected;
    }
    if (bad) fprintf(stderr,"mismatches=%u\n",bad);
    check(!bad,"RGA output");
    verified++;
}
static void draw(uint32_t *dest,const uint32_t *src,int sw,int sh) {
    if (!blits) {
        check(target->w==480 && target->h==800 && box.x==0 && box.w==480 &&
              ((sw==480 && sh==800 && !box.y && box.h==800) ||
               (sw==1280 && sh==720 && box.y==265 && box.h==270)),"RGA size");
        engine=raster_create(sw,sh,sw,0);
    }
    access_plane(&engine.src,DMA_BUF_SYNC_START|DMA_BUF_SYNC_WRITE);
    memcpy(engine.src.mem,src,engine.src.bytes);
    access_plane(&engine.src,DMA_BUF_SYNC_END|DMA_BUF_SYNC_WRITE);
    raster_run(&engine);
    if (!blits) check(rga_open(),"RGA descriptor");
    blits++;
    access_plane(&engine.dst,DMA_BUF_SYNC_START|DMA_BUF_SYNC_READ);
    memcpy(dest+box.y*480,engine.dst.mem,engine.dst.bytes);
    access_plane(&engine.dst,DMA_BUF_SYNC_END|DMA_BUF_SYNC_READ);
    if (scripted) check_blit(dest,src,sw,sh);
}
static void raster_finish(void) {
    if (blits) raster_close(&engine);
    check(blits && blits==changes,"RGA count");
    printf("device=rga heap=system blits=%u verified=%u flat=%llu edges=%llu margins=%llu lit=%llu\n",
           blits,verified,(unsigned long long)flat_pixels,(unsigned long long)edges,
           (unsigned long long)margins,(unsigned long long)lit);
    if (scripted)
        check(verified==blits && lit && flat_pixels && !pending && !discarded &&
              shown==changes && matched==shown,"RGA presentation");
}
