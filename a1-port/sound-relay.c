// SPDX-License-Identifier: MIT
// Read only the first four seconds of a growing QEMU WAV in private tmpfs.
// Fail closed on other layouts and on any non-zero PCM. No capture or mixer.
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static int header(const uint8_t *h) {
    static const uint8_t fmt[]={
        'W','A','V','E','f','m','t',' ',16,0,0,0,1,0,2,0,128,187,0,0,
        0,238,2,0,4,0,16,0,'d','a','t','a'
    };
    return !memcmp(h,"RIFF",4) && !memcmp(h+8,fmt,sizeof fmt);
}
int main(int argc,char **argv) {
    if (argc!=2 || isatty(1)) return 2;
    int fd=open(argv[1],O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK);
    if (fd<0) return 3;
    struct stat st;
    if (fstat(fd,&st) || !S_ISREG(st.st_mode) || st.st_size<144044) return 4;
    uint8_t h[44];
    if (read(fd,h,44)!=44 || !header(h)) return 5;
    enum { block=4800*4, blocks=40 };
    uint8_t buf[block];
    static const uint8_t zero[block];
    for (int i=0;i<blocks;i++) {
        size_t used=0;
        for (int tries=0;used<block;tries++) {
            ssize_t n=read(fd,buf+used,block-used);
            if (n<0 || tries>150) return 6;
            if (!n) usleep(10000);
            used+=n;
        }
        if (memcmp(buf,zero,block)) return 7;
        for (size_t off=0;off<block;) {
            ssize_t n=write(1,buf+off,block-off);
            if (n<=0) return 8;
            off+=n;
        }
    }
    fprintf(stderr,"A1RELAY frames=192000 bytes=768000 nonzero=0\n");
    return close(fd)!=0;
}
