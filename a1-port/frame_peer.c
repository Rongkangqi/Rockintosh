/* A private QEMU stream peer. Only AF_UNIX, fixed synthetic Ethernet frames, no IP. */
#include <arpa/inet.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

static int enqueue(int fd, size_t n, int seq) {
    static const uint8_t header[] = {
        2,0x35,0x76,0,0,1, 2,0x35,0x76,0,0,2, 0x88,0xb5
    };
    uint8_t msg[4+160] = {0};
    uint32_t size = htonl(n);
    if (n > 160 || n < 60) return 1;
    memcpy(msg, &size, sizeof(size));
    memcpy(msg+4, header, sizeof(header));
    for (size_t i=14; i<n; i++) msg[4+i] = (uint8_t)(seq * 31 + i);
    for (size_t sent=0; sent<4+n;) {
        ssize_t r = send(fd, msg+sent, 4+n-sent, MSG_NOSIGNAL);
        if (r <= 0) return 1;
        sent += (size_t)r;
    }
    printf("sent=%zu\n", n);
    fflush(stdout);
    return 0;
}

int main(int argc, char **argv) {
    const size_t lengths[] = {60, 94, 142};
    struct sockaddr_un addr = {.sun_family = AF_UNIX};
#ifdef A1_RX_TRIAL
    if (argc!=3) return 2;
    int frames;
    if (!strcmp(argv[2],"quiet")) frames=0;
    else if (!strcmp(argv[2],"three")) frames=3;
    else if (!strcmp(argv[2],"cycle")) frames=288;
    else return 2;
#else
    if (argc!=2) return 2;
#endif
    if (strlen(argv[1])!=17 || strncmp(argv[1],"./vol.",6) ||
        strcmp(argv[1]+12,"/wire") || memchr(argv[1]+6,'/',6)) return 2;
    memcpy(addr.sun_path,argv[1],18);
    int fd=-1;
    for (int trial=0; trial<80; trial++) {
        fd=socket(AF_UNIX, SOCK_STREAM, 0);
        if (fd<0) return 3;
        if (connect(fd,(struct sockaddr *)&addr,sizeof(addr))==0) break;
        close(fd);
        fd=-1;
        usleep(250000);
    }
    if (fd<0) return 4;
    puts("connected=unix");
    fflush(stdout);
    sleep(85);
#ifdef A1_RX_TRIAL
    for (int i=0;i<288;i++) {
        if (i<frames && enqueue(fd,lengths[i%3],i+1)) return 5;
        usleep(100000);
    }
#else
    for (int i=0; i<3; i++) {
        if (enqueue(fd,lengths[i],i+1)) return 5;
        sleep(4);
    }
#endif
    sleep(15);
    close(fd);
    return 0;
}
