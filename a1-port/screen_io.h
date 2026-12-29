// SPDX-License-Identifier: MIT
// Touch-to-USB adapter for a single local QEMU session.
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/time.h>

struct area { int x,y,w,h; };
static struct area fit(int sw,int sh,int w,int h) {
    int dw=w, dh=h;
    if ((int64_t)sw*h < (int64_t)w*sh) dw=sw*h/sh;
    else dh=sh*w/sw;
    return (struct area){(w-dw)/2,(h-dh)/2,dw,dh};
}
static int axis_value(int offset, int size) {
    if (offset<0) return 0;
    if (offset>=size-1) return 32767;
    return (offset*32767+(size-1)/2)/(size-1);
}
static int qfd=-1;
static unsigned request_id,acked;
static int qline(char *line,size_t size) {
    size_t used=0;
    while (used+1<size) {
        char c;
        if (read(qfd,&c,1)!=1) return 0;
        if (c=='\n') { line[used]=0; return 1; }
        if (c!='\r') line[used++]=c;
    }
    return 0;
}
static int exchange(const char *body) {
    char cmd[1024],line[4096],a[80],b[80];
    unsigned id=++request_id;
    int n=snprintf(cmd,sizeof cmd,"{%s,\"id\":%u}\n",body,id);
    if (n<=0 || n>=(int)sizeof cmd || send(qfd,cmd,n,MSG_NOSIGNAL)!=n) return 0;
    // QEMU 11.1.4 replies with an empty object for these commands. Ignore events.
    snprintf(a,sizeof a,"{\"return\": {}, \"id\": %u}",id);
    snprintf(b,sizeof b,"{\"id\": %u, \"return\": {}}",id);
    for (int i=0;i<32 && qline(line,sizeof line);i++) {
        if (strstr(line,"\"event\":")) continue;
        return !strcmp(line,a) || !strcmp(line,b);
    }
    return 0;
}
static int connect_monitor(const char *name) {
    struct sockaddr_un addr={.sun_family=AF_UNIX};
    if (strlen(name)>=sizeof addr.sun_path) return 0;
    strcpy(addr.sun_path,name);
    qfd=socket(AF_UNIX,SOCK_STREAM|SOCK_CLOEXEC,0);
    if (qfd<0) return 0;
    struct timeval timeout={.tv_sec=2};
    if (setsockopt(qfd,SOL_SOCKET,SO_RCVTIMEO,&timeout,sizeof timeout) ||
        setsockopt(qfd,SOL_SOCKET,SO_SNDTIMEO,&timeout,sizeof timeout) ||
        connect(qfd,(struct sockaddr *)&addr,sizeof addr)) return 0;
    char line[4096];
    return qline(line,sizeof line) && !strncmp(line,"{\"QMP\":",7) &&
        exchange("\"execute\":\"qmp_capabilities\"");
}
static int pointer_event(int x,int y,int button) {
    const char *tail=button<0 ? "" : button ?
        ",{\"type\":\"btn\",\"data\":{\"button\":\"left\",\"down\":true}}" :
        ",{\"type\":\"btn\",\"data\":{\"button\":\"left\",\"down\":false}}";
    char body[512];
    int len=snprintf(body,sizeof body,
        "\"execute\":\"input-send-event\",\"arguments\":{\"events\":["
        "{\"type\":\"abs\",\"data\":{\"axis\":\"x\",\"value\":%d}},"
        "{\"type\":\"abs\",\"data\":{\"axis\":\"y\",\"value\":%d}}%s]}",x,y,tail);
    if (len<0 || len>=(int)sizeof body || !exchange(body)) return 0;
    ++acked;
    return 1;
}
