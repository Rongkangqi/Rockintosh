// SPDX-License-Identifier: MIT
// Count resident host pages in an explicitly supplied sealed QEMU RAM memfd.
// The mapping never has read or write permissions. No RAM bytes are sampled.
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
enum { PAGE=4096, MIB=1024*1024, PAGES=4672*(MIB/PAGE) };
static unsigned char bits[PAGES];

static unsigned sum(size_t first,size_t end) {
    unsigned total=0;
    for (size_t i=first;i<end;i++) total+=bits[i]&1;
    return total;
}
int main(int argc,char **argv) {
    if (argc!=2 || sysconf(_SC_PAGESIZE)!=PAGE) return 2;
    const size_t len=(size_t)PAGES*PAGE;
    struct stat st;
    int fd=open(argv[1],O_RDONLY|O_CLOEXEC);
    int seals=fd<0?-1:fcntl(fd,F_GET_SEALS);
    if (fd<0 || seals<0 || !(seals&F_SEAL_SHRINK) || !(seals&F_SEAL_GROW) ||
        fstat(fd,&st) || !S_ISREG(st.st_mode) || st.st_nlink || st.st_uid ||
        st.st_size!=(off_t)len) return 3;
    void *ptr=mmap(NULL,len,PROT_NONE,MAP_SHARED,fd,0);
    close(fd);
    if (ptr==MAP_FAILED || mincore(ptr,len,bits) || munmap(ptr,len)) return 4;
    // virt RAM starts at 1 GiB. All boundaries below are guest physical.
    const size_t start=(0x62f04000ULL-0x40000000ULL)/PAGE;
    const size_t old=start+(1ULL<<30)/PAGE;
    const size_t boundary=(3ULL<<30)/PAGE;
    const size_t end=start+(4ULL<<30)/PAGE;
    printf("page=%d prefix=%u old=%u extra=%u high=%u tail=%u\n",PAGE,
           sum(0,start),sum(start,old),sum(old,boundary),sum(boundary,end),sum(end,PAGES));
    return 0;
}
