// SPDX-License-Identifier: MIT
// No IP socket or bridge. A single exchange with a local QEMU stream.
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <sys/un.h>
#include <unistd.h>
#include "arp-frames.h"

static int read_frame(int fd, uint8_t *buf) {
    uint32_t size;
    ssize_t got=recv(fd,&size,4,MSG_WAITALL);
    if (!got || (got<0 && errno==ECONNRESET)) return 0;
    if (got!=4 || ntohl(size)<14 || ntohl(size)>1536) return -1;
    size=ntohl(size);
    return recv(fd,buf,size,MSG_WAITALL)==size ? (int)size : -1;
}

int main(int argc,char **argv) {
    struct sockaddr_un addr={.sun_family=AF_UNIX};
    if (argc!=3 || strlen(argv[1])!=11 || strncmp(argv[1],"./ip.",5) ||
        strspn(argv[1]+5,"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")!=6 ||
        (strcmp(argv[2],"ask") && strcmp(argv[2],"echo") && strcmp(argv[2],"quiet"))) return 2;
    snprintf(addr.sun_path,sizeof addr.sun_path,"%s/wire",argv[1]);
    int fd=-1;
    for (int i=0;i<80;i++) {
        fd=socket(AF_UNIX,SOCK_STREAM|SOCK_CLOEXEC,0);
        if (fd<0) return 3;
        if (!connect(fd,(struct sockaddr *)&addr,sizeof addr)) break;
        close(fd); fd=-1; usleep(100000);
    }
    struct timeval t={.tv_sec=120};
    if (fd<0 || setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,&t,sizeof t)) return 4;
    puts("connected=unix");
    fflush(stdout);
    // IPv4 192.0.2.2 -> 192.0.2.1, ICMP Echo, fixed payload and checksums.
    static const uint8_t echo[64]={
        0,0,0,60,
        2,0x35,0x76,0,0,1, 2,0x35,0x76,0,0,2, 8,0,
        0x45,0,0,44,0x35,0x76,0,0,64,1,0xc1,0x57,192,0,2,2,192,0,2,1,
        8,0,0xe5,0xb5,0x35,0x76,0,1,
        'R','K','3','5','7','6','-','E','C','H','O','-','0','0','0','1'
    };
    int asked=0;
    for (int i=0;i<16;i++) {
        uint8_t buf[1536];
        int n=read_frame(fd,buf);
        if (!n) { close(fd); puts("closed=unix"); return 0; }
        if (n<0) return 5;
        printf("guest=%d\n",n);
        if (i==0 && n==(int)sizeof announcement && !memcmp(buf,announcement,sizeof announcement)
            && strcmp(argv[2],"quiet")) {
            if (send(fd,request,sizeof request,MSG_NOSIGNAL)!=sizeof request) return 6;
            asked=1;
            puts("ask=60");
        } else if (asked && i==1 && n==(int)sizeof reply && !memcmp(buf,reply,sizeof reply)
                   && !strcmp(argv[2],"echo")) {
            if (send(fd,echo,sizeof echo,MSG_NOSIGNAL)!=sizeof echo) return 7;
            puts("echo=60");
        }
        fflush(stdout);
    }
    return 8;
}
