// SPDX-License-Identifier: MIT
// Only fixed-size, exact diagnostic echo frames may cross the direct link.
static uint16_t word(const uint8_t *p) {
    return (p[0]<<8)|p[1];
}
static int checksum_ok(const uint8_t *p, size_t len) {
    uint32_t sum=0;
    for (;len>=2;len-=2,p+=2) sum+=word(p);
    if (len) sum+=*p<<8;
    while (sum>>16) sum=(sum&65535)+(sum>>16);
    return sum==65535;
}
static int packet_ok(const uint8_t *f,size_t n,unsigned seq,int reply) {
    static const uint16_t lengths[]={60,95,142,1472};
    const uint8_t src=reply?1:2,dst=3-src;
    const uint8_t hdr[]={2,0x35,0x76,0,0,dst,2,0x35,0x76,0,0,src,8,0,0x45,0};
    const uint8_t addr[]={192,0,2,src,192,0,2,dst};
    if (seq<1 || seq>320 || n!=lengths[(seq-1)%4] || memcmp(f,hdr,sizeof hdr) ||
        word(f+16)!=n-14 || (!reply && word(f+18)!=seq) ||
        (word(f+20)!=0 && word(f+20)!=0x4000) || f[22]!=64 || f[23]!=1 ||
        memcmp(f+26,addr,8) || !checksum_ok(f+14,20) || word(f+34)!=(reply?0:0x800) ||
        word(f+38)!=0x3576 || word(f+40)!=seq || !checksum_ok(f+34,n-34)) return 0;
    for (size_t i=42;i<n;i++) if (f[i]!=(uint8_t)(seq*31+i)) return 0;
    return 1;
}
static int exchange(int vm,int fd,FILE *out) {
    struct timeval tv={.tv_sec=4};
    if (setsockopt(vm,SOL_SOCKET,SO_RCVTIMEO,&tv,sizeof tv) ||
        setsockopt(vm,SOL_SOCKET,SO_SNDTIMEO,&tv,sizeof tv)) return 1;
    uint8_t frame[4+1472];
    for (unsigned seq=0;seq<=320;seq++) {
        ssize_t n=recv(fd,frame+4,sizeof frame-4,MSG_TRUNC);
        if (n<=0 || n>1472) return 2;
        if (!seq) {
            if (n!=60 || packet_ok(frame+4,n,1,0)) return 3;
            frame[4+59]^=1;
            if (!packet_ok(frame+4,n,1,0)) return 4;
            fprintf(out,"rejected=60\n");
            continue;
        }
        if (!packet_ok(frame+4,n,seq,0)) return 5;
        uint32_t size=htonl(n);
        memcpy(frame,&size,4);
        for (ssize_t pos=0;pos<n+4;) {
            ssize_t sent=send(vm,frame+pos,n+4-pos,MSG_NOSIGNAL);
            if (sent<=0) return 6;
            pos+=sent;
        }
        fprintf(out,"request=%u bytes=%zd\n",seq,n);
        if (recv(vm,&size,4,MSG_WAITALL)!=4 || ntohl(size)!=(uint32_t)n ||
            recv(vm,frame+4,n,MSG_WAITALL)!=n || !packet_ok(frame+4,n,seq,1)) return 7;
        if (send(fd,frame+4,n,MSG_NOSIGNAL)!=n) return 8;
        fprintf(out,"response=%u bytes=%zd\n",seq,n);
    }
    return 0;
}
