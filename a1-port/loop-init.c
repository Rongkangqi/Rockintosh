// SPDX-License-Identifier: MIT
// PID 1 of an isolated, diskless test VM only. ICMP handled by guest Linux.
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <net/if.h>
#include <net/if_arp.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <unistd.h>

static void idle(void) {
    for (;;) sleep(1);
}
static void insist(int ok, const char *part) {
    if (!ok) {
        printf("A1LOOP error=%s errno=%d\n",part,errno);
        idle();
    }
}
static void ipv4(struct sockaddr *addr,const char *ip) {
    struct sockaddr_in a={.sin_family=AF_INET};
    insist(inet_pton(AF_INET,ip,&a.sin_addr)==1,"address");
    memcpy(addr,&a,sizeof a);
}
static unsigned long long count(const char *field) {
    char path[128];
    snprintf(path,sizeof path,"/sys/class/net/eth0/statistics/%s",field);
    FILE *f=fopen(path,"r");
    unsigned long long n=0;
    insist(f && fscanf(f,"%llu",&n)==1,"stats");
    fclose(f);
    return n;
}
static unsigned long irq_count(const char *name) {
    FILE *f=fopen("/proc/interrupts","r");
    insist(f!=NULL,"proc");
    char line[512];
    unsigned long n=0;
    int found=0;
    while (fgets(line,sizeof line,f)) {
        if (!strstr(line,name)) continue;
        found++;
        insist(sscanf(line," %*u: %lu",&n)==1,"irq-count");
    }
    fclose(f);
    insist(found==1,"irq-vector");
    return n;
}
int main(void) {
    if (getpid()!=1) return 2;
    setvbuf(stdout,NULL,_IONBF,0);
    insist(mkdir("/sys",0755)==0 || errno==EEXIST,"mkdir");
    insist(mount("sysfs","/sys","sysfs",0,NULL)==0,"sysfs");
    insist(mkdir("/proc",0755)==0 || errno==EEXIST,"mkdir");
    insist(mount("proc","/proc","proc",0,NULL)==0,"procfs");
    int fd=socket(AF_INET,SOCK_DGRAM,0);
    insist(fd>=0,"socket");
    struct ifreq iface={.ifr_name="eth0"};
    const unsigned char mac[]={2,0x35,0x76,0,0,1};
    insist(!ioctl(fd,SIOCGIFHWADDR,&iface) &&
           !memcmp(iface.ifr_hwaddr.sa_data,mac,6),"mac");
    char link[256]={0};
    ssize_t len=readlink("/sys/class/net/eth0/device/driver",link,sizeof(link)-1);
    insist(len>11 && !strcmp(link+len-11,"/virtio_net"),"virtio");
    ipv4(&iface.ifr_addr,"192.0.2.1");
    insist(!ioctl(fd,SIOCSIFADDR,&iface),"setip");
    ipv4(&iface.ifr_netmask,"255.255.255.0");
    insist(!ioctl(fd,SIOCSIFNETMASK,&iface),"mask");
    iface.ifr_flags=IFF_UP;
    insist(!ioctl(fd,SIOCSIFFLAGS,&iface),"up");
    struct arpreq arp={.arp_flags=ATF_PERM|ATF_COM};
    memcpy(arp.arp_dev,"eth0",5);
    ipv4(&arp.arp_pa,"192.0.2.2");
    arp.arp_ha.sa_family=ARPHRD_ETHER;
    memcpy(arp.arp_ha.sa_data,mac,6);
    arp.arp_ha.sa_data[5]=2;
    insist(!ioctl(fd,SIOCSARP,&arp),"arp");
    close(fd);
    insist(!count("rx_packets") && !count("tx_packets"),"baseline");
    unsigned long rx=irq_count("virtio0-input.0");
    unsigned long tx=irq_count("virtio0-output.0");
    puts("A1LOOP ready=virtio_net rx=0 tx=0");
    for (int i=0;i<900;i++) {
        usleep(100000);
        if (count("tx_packets")>=320) {
            usleep(200000);
            printf("A1LOOP rx_irq=%lu tx_irq=%lu\n",irq_count("virtio0-input.0")-rx,
                   irq_count("virtio0-output.0")-tx);
            printf("A1LOOP rx=%llu tx=%llu rxbytes=%llu txbytes=%llu errors=%llu dropped=%llu\n",
                count("rx_packets"),count("tx_packets"),count("rx_bytes"),count("tx_bytes"),
                count("rx_errors")+count("tx_errors"),count("rx_dropped")+count("tx_dropped"));
            idle();
        }
    }
    puts("A1LOOP timeout");
    idle();
    return 0;
}
