// SPDX-License-Identifier: MIT
// Direct-link diagnostic only. Never forward arbitrary traffic or guest replies.
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <sys/un.h>
#include <unistd.h>

#ifdef A1_LOOP
#include "loop-peer.h"
#ifdef A1_XNU
#include "arp-frames.h"

static int prepare_xnu(int vm) {
    struct timeval t={.tv_sec=85};
    uint8_t buf[42];
    uint32_t size;
    return setsockopt(vm,SOL_SOCKET,SO_RCVTIMEO,&t,sizeof t) ||
        recv(vm,&size,4,MSG_WAITALL)!=4 || ntohl(size)!=sizeof announcement ||
        recv(vm,buf,sizeof buf,MSG_WAITALL)!=sizeof buf || memcmp(buf,announcement,sizeof buf) ||
        send(vm,request,sizeof request,MSG_NOSIGNAL)!=sizeof request ||
        recv(vm,&size,4,MSG_WAITALL)!=4 || ntohl(size)!=sizeof reply ||
        recv(vm,buf,sizeof buf,MSG_WAITALL)!=sizeof buf || memcmp(buf,reply,sizeof buf);
}
#endif
#else
static int known(const uint8_t *pkt, size_t n, unsigned index) {
    const size_t lens[]={60,94,142};
    const uint8_t hdr[]={2,0x35,0x76,0,0,1,2,0x35,0x76,0,0,2,0x88,0xb5};
    if (index>=3 || n!=lens[index] || memcmp(pkt,hdr,sizeof hdr)) return 0;
    for (size_t i=sizeof hdr;i<n;i++)
        if (pkt[i]!=(uint8_t)((index+1)*31+i)) return 0;
    return 1;
}
#endif

static int linklocal(const char *ip, struct sockaddr_in *addr, uint16_t port) {
    addr->sin_family=AF_INET;
    addr->sin_port=htons(port);
    return inet_pton(AF_INET,ip,&addr->sin_addr)==1 &&
           (ntohl(addr->sin_addr.s_addr)>>16)==0xa9fe;
}

static int endpoints(const char *path) {
    int file=-1;
    for (int i=0;i<500;i++) {
        file=open(path,O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK);
        if (file>=0) break;
        if (errno!=ENOENT) return -1;
        usleep(250000);
    }
    struct stat st;
    char line[64]={0},local[16],peer[16],tail;
    if (file<0 || fstat(file,&st) || !S_ISREG(st.st_mode) || st.st_uid ||
        st.st_nlink!=1 || (st.st_mode&077) || st.st_size>40 || st.st_size<1 ||
        read(file,line,sizeof(line)-1)!=st.st_size) return -1;
    close(file);
    if (unlink(path) || sscanf(line,"%15s %15s %c",local,peer,&tail)!=2) return -1;
    struct sockaddr_in src={0},dst={0};
    if (!linklocal(local,&src,51376) || !linklocal(peer,&dst,51377) ||
        src.sin_addr.s_addr==dst.sin_addr.s_addr) return -1;
    int fd=socket(AF_INET,SOCK_DGRAM|SOCK_CLOEXEC,0);
    struct timeval tv={.tv_sec=6};
    if (fd<0 || setsockopt(fd,SOL_SOCKET,SO_BINDTODEVICE,"eth0",sizeof "eth0") ||
        setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,&tv,sizeof tv) ||
        bind(fd,(struct sockaddr *)&src,sizeof src) ||
        connect(fd,(struct sockaddr *)&dst,sizeof dst)) return -1;
    return fd;
}

int main(int argc,char **argv) {
#ifdef A1_XNU
    if (argc!=2 || strlen(argv[1])!=11 || strncmp(argv[1],"./ip.",5) ||
        strspn(argv[1]+5,"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")!=6)
        return 2;
#else
    if (argc!=2 || strlen(argv[1])!=12 || strncmp(argv[1],"./vol.",6) ||
        strspn(argv[1]+6,"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")!=6)
        return 2;
#endif
    struct sockaddr_un addr={.sun_family=AF_UNIX};
    char ctl[32],path[32];
    snprintf(addr.sun_path,sizeof addr.sun_path,"%s/wire",argv[1]);
    snprintf(ctl,sizeof ctl,"%s/link.addr",argv[1]);
    snprintf(path,sizeof path,"%s/ingress",argv[1]);
    int vm=-1;
    for (int i=0;i<80;i++) {
        vm=socket(AF_UNIX,SOCK_STREAM|SOCK_CLOEXEC,0);
        if (vm<0) return 3;
        if (!connect(vm,(struct sockaddr *)&addr,sizeof addr)) break;
        close(vm); vm=-1; usleep(250000);
    }
    if (vm<0) return 4;
    puts("connected=unix"); fflush(stdout);
#ifdef A1_XNU
    if (prepare_xnu(vm)) return 13;
    puts("arp=ok"); fflush(stdout);
#endif
    int fd=endpoints(ctl);
    if (fd<0) return 5;
    FILE *out=fopen(path,"wx");
    if (!out) return 6;
    setvbuf(out,NULL,_IOLBF,0);
    fprintf(out,"ready=eth0 transport=udp source=direct\n");
#ifdef A1_LOOP
#ifdef A1_XNU
    int ret=exchange(vm,fd,out);
    if (ret) return 20+ret;
#else
    if (exchange(vm,fd,out)) return 12;
#endif
    close(fd);
    fprintf(out,"closed=udp\n"); fclose(out);
#else
    unsigned valid=0,bad=0;
    for (int i=0;i<4;i++) {
        uint8_t pkt[4+142];
        ssize_t n=recv(fd,pkt+4,sizeof(pkt)-4,MSG_TRUNC);
        if (n<0) return 7;
        if (!known(pkt+4,(size_t)n,valid)) {
            if (i!=0 || n!=60) return 8;
            bad++;
            fprintf(out,"rejected=%zd\n",n);
            continue;
        }
        if (!bad) return 9;
        uint32_t sz=htonl((uint32_t)n);
        memcpy(pkt,&sz,4);
        for (ssize_t off=0;off<n+4;) {
            ssize_t k=send(vm,pkt+off,(size_t)(n+4-off),MSG_NOSIGNAL);
            if (k<=0) return 10;
            off+=k;
        }
        valid++;
        fprintf(out,"accepted=%zd\n",n);
        printf("sent=%zd\n",n); fflush(stdout);
    }
    if (bad!=1 || valid!=3) return 11;
    close(fd);
    fprintf(out,"closed=udp\n"); fclose(out);
    sleep(10);
#endif
    close(vm);
    return 0;
}
