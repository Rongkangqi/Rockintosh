// SPDX-License-Identifier: MIT
// Start one local session in a new network namespace with no inherited sockets.
#define _GNU_SOURCE
#include <dirent.h>
#include <stdlib.h>
#include <fcntl.h>
#include <sched.h>
#include <stdio.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/stat.h>
#include <unistd.h>

static int fail(const char *why) { perror(why); return 2; }

int main(int argc, char **argv) {
    if (argc!=2 || (strcmp(argv[1],"check") && strcmp(argv[1],"scripted")
                    && strcmp(argv[1],"plain") && strcmp(argv[1],"focus"))) return 2;
    struct stat a,b;
    int fd=open("/dev/null",O_RDONLY);
    if (fd<0 || dup2(fd,0)<0) return fail("stdin");
    DIR *fds=opendir("/proc/self/fd");
    if (!fds) return fail("fd list");
    struct dirent *e;
    while ((e=readdir(fds))) {
        int n=atoi(e->d_name);
        if (n>2 && n!=dirfd(fds) && close(n)) return fail("close");
    }
    closedir(fds);
    if (stat("/proc/self/ns/net",&a) || unshare(CLONE_NEWNET)
        || stat("/proc/self/ns/net",&b) || a.st_ino==b.st_ino)
        return fail("net namespace");
    if (prctl(PR_SET_NO_NEW_PRIVS,1,0,0,0)) return fail("no_new_privs");
    if (!strcmp(argv[1],"check")) { puts("offline ok"); return 0; }
    if (fstat(1,&a) || !S_ISREG(a.st_mode) || fstat(2,&b) || !S_ISREG(b.st_mode))
        return 2;
    char *env[]={"PATH=/usr/bin:/bin:/usr/sbin:/sbin","LC_ALL=C","TZ=UTC",
                 "XDG_RUNTIME_DIR=/var/run","WAYLAND_DISPLAY=wayland-0",NULL};
    char *params[]={"sh","./local-session.sh",argv[1],NULL};
    execve("/bin/sh",params,env);
    return fail("session");
}
