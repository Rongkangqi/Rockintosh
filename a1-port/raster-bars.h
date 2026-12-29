// SPDX-License-Identifier: MIT
static const unsigned char limited[][3]={
    {16,128,128},{235,128,128},{63,102,240},{173,42,26},
    {32,240,118},{188,154,16},{78,214,230},{219,16,138}
};
static const unsigned rgb[]={0,0xffffff,0xff0000,0x00ff00,0x0000ff,0x00ffff,0xff00ff,0xffff00};
static unsigned patch(int x,int y,int w,int h,int k) {
    return (8*x/w+3*(y>=h/2)+k)%8;
}
static void fill(struct raster *r,int k) {
    struct plane *p=&r->src;
    int w=p->desc.width,h=p->desc.height,stride=p->desc.wstride;
    access_plane(p,DMA_BUF_SYNC_START|DMA_BUF_SYNC_WRITE);
    memset(p->mem,0x91,p->bytes);
    for (int y=0;y<h;y++) for (int x=0;x<w;x++) {
        unsigned i=patch(x,y,w,h,k);
        if (r->nv12) {
            p->mem[y*stride+x]=limited[i][0];
            if (!((x|y)&1))
                memcpy(p->mem+(h+y/2)*stride+x,limited[i]+1,2);
        } else {
            ((uint32_t *)p->mem)[y*stride+x]=rgb[i];
        }
    }
    access_plane(p,DMA_BUF_SYNC_END|DMA_BUF_SYNC_WRITE);
}
