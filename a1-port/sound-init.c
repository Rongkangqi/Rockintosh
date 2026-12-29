// SPDX-License-Identifier: MIT
// PID 1 for the diskless A1 Linux audio control. Playback only, always silent.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sound/asound.h>
#include <unistd.h>

static void check(int ok,const char *what) {
    if (ok) return;
    printf("A1SOUND error=%s errno=%d\n",what,errno);
    reboot(RB_POWER_OFF);
    for (;;) sleep(1);
}
static void fs(const char *type,const char *where) {
    check(!mkdir(where,0755) || errno==EEXIST,"mkdir");
    check(!mount(type,where,type,0,NULL),type);
}
static void mask(struct snd_pcm_hw_params *p,int key,unsigned int v) {
    struct snd_mask *m=p->masks+(key-SNDRV_PCM_HW_PARAM_FIRST_MASK);
    memset(m,0,sizeof *m);
    m->bits[v/32]=1u<<(v%32);
}
static void exact(struct snd_pcm_hw_params *p,int key,unsigned int value) {
    struct snd_interval *i=p->intervals+(key-SNDRV_PCM_HW_PARAM_FIRST_INTERVAL);
    i->min=i->max=value;
    i->integer=1;
}

int main(void) {
    if (getpid()!=1) return 2;
    setvbuf(stdout,NULL,_IONBF,0);
    fs("devtmpfs","/dev");
    fs("proc","/proc");
    int fd=-1;
    for (int i=0;i<200 && fd<0;i++) {
        usleep(50000);
        fd=open("/dev/snd/pcmC0D0p",O_WRONLY);
    }
    check(fd>=0,"device");
    FILE *f=fopen("/proc/asound/card0/stream0","r");
    check(f!=NULL,"USB stream");
    char buf[2048]={0};
    check(fread(buf,1,sizeof(buf)-1,f)>0 && strstr(buf,"Playback:") &&
          strstr(buf,"48000") && strstr(buf,"S16_LE"),"stream format");
    fclose(f);
    enum { rate=48000, period=480, periods=24, size=period*periods, seconds=6 };
    struct snd_pcm_hw_params p={0};
    for (unsigned i=0;i<sizeof p.masks/sizeof p.masks[0];i++)
        memset(p.masks+i,0xff,sizeof p.masks[0]);
    for (unsigned i=0;i<sizeof p.intervals/sizeof p.intervals[0];i++)
        p.intervals[i].max=UINT_MAX;
    p.rmask=UINT_MAX;
    mask(&p,SNDRV_PCM_HW_PARAM_ACCESS,SNDRV_PCM_ACCESS_RW_INTERLEAVED);
    mask(&p,SNDRV_PCM_HW_PARAM_FORMAT,SNDRV_PCM_FORMAT_S16_LE);
    mask(&p,SNDRV_PCM_HW_PARAM_SUBFORMAT,SNDRV_PCM_SUBFORMAT_STD);
    exact(&p,SNDRV_PCM_HW_PARAM_RATE,rate);
    exact(&p,SNDRV_PCM_HW_PARAM_CHANNELS,2);
    exact(&p,SNDRV_PCM_HW_PARAM_PERIOD_SIZE,period);
    exact(&p,SNDRV_PCM_HW_PARAM_BUFFER_SIZE,size);
    check(ioctl(fd,SNDRV_PCM_IOCTL_HW_PARAMS,&p)==0,"hardware");
    struct snd_pcm_sw_params sw={
        .period_step=1,.avail_min=period,.xfer_align=1,
        .start_threshold=size-period,.stop_threshold=size,.boundary=size
    };
    while (sw.boundary*2<=LONG_MAX-size) sw.boundary*=2;
    check(!ioctl(fd,SNDRV_PCM_IOCTL_SW_PARAMS,&sw),"software");
    check(!ioctl(fd,SNDRV_PCM_IOCTL_PREPARE),"prepare");
    printf("A1SOUND playback=usb rate=%d channels=2 format=S16_LE period=%d buffer=%d\n",
           rate,period,size);
    static int16_t zero[2*period];
    for (int i=1;i<=seconds*rate/period;i++) {
        struct snd_xferi x={.buf=zero,.frames=period};
        check(ioctl(fd,SNDRV_PCM_IOCTL_WRITEI_FRAMES,&x)>=0 && x.result==period,"write");
        if (i*period%rate==0) {
            struct snd_pcm_status s;
            check(!ioctl(fd,SNDRV_PCM_IOCTL_STATUS,&s) && s.state==SNDRV_PCM_STATE_RUNNING,
                  "running");
            printf("A1SOUND running=%d\n",i*period);
        }
    }
    check(!ioctl(fd,SNDRV_PCM_IOCTL_DRAIN),"drain");
    check(!close(fd),"close");
    puts("A1SOUND drained=288000");
    usleep(250000);
    reboot(RB_POWER_OFF);
    for (;;) sleep(1);
}
