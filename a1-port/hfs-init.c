// SPDX-License-Identifier: MIT
// PID 1 in a disposable Linux VM. The only block device is a private copy.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <linux/fs.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <unistd.h>

static void finish(void) {
    sync();
    reboot(RB_POWER_OFF);
    for (;;) sleep(1);
}
static void check(int ok, const char *what) {
    if (!ok) {
        printf("A1HFS failed %s errno=%d\n",what,errno);
        finish();
    }
}
static int exists(const char *p) {
    struct stat s;
    return lstat(p,&s)==0;
}
static const char prefix[] =
    "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
    "<plist version=\"1.0\"><dict><key>Label</key><string>org.rockintosh.";
static const char arguments[] =
    "</string><key>ProgramArguments</key><array>";
static const char suffix[] =
    "</array><key>RunAtLoad</key><true/>"
    "<key>StandardOutPath</key><string>/dev/console</string>"
    "<key>StandardErrorPath</key><string>/dev/console</string>"
    "</dict></plist>\n";

static void job(const char *label, const char *args) {
    char path[192], payload[2048], readback[2048];
    int n=snprintf(path,sizeof path,"/mnt/Library/LaunchDaemons/org.rockintosh.%s.plist",label);
    check(n>0 && n<(int)sizeof path,"path");
    n=snprintf(payload,sizeof payload,"%s%s%s%s%s",prefix,label,arguments,args,suffix);
    check(n>0 && n<(int)sizeof payload,"plist");
    int fd=open(path,O_CREAT|O_EXCL|O_RDWR|O_NOFOLLOW,0644);
    check(fd>=0,"create");
    check(write(fd,payload,n)==n && fsync(fd)==0,"save");
    check(pread(fd,readback,sizeof readback,0)==n && !memcmp(payload,readback,n),"readback");
    struct stat s;
    check(fstat(fd,&s)==0 && S_ISREG(s.st_mode) && s.st_uid==0 && (s.st_mode&0777)==0644,"metadata");
    check(close(fd)==0,"close");
    printf("A1HFS added %s size=%d\n",label,n);
}

int main(void) {
    setvbuf(stdout,NULL,_IONBF,0);
    umask(022);
    check(getpid()==1,"pid");
    check(mkdir("/dev",0755)==0 || errno==EEXIST,"dev");
    check(!mount("devtmpfs","/dev","devtmpfs",0,NULL),"devtmpfs");
    check(!mkdir("/mnt",0755),"mnt");
    for (int i=0;i<10 && !exists("/dev/vda");++i) sleep(1);
    int disk=open("/dev/vda",O_RDONLY|O_NOFOLLOW);
    unsigned long long size=0;
    unsigned char sig[4];
    check(disk>=0 && !exists("/dev/vdb") && ioctl(disk,BLKGETSIZE64,&size)==0 &&
          size==167546880 && pread(disk,sig,4,1024)==4 && !memcmp(sig,"HX\0\5",4),"image");
    close(disk);
    check(!mount("/dev/vda","/mnt","hfsplus",MS_NOSUID|MS_NODEV|MS_NOEXEC,NULL),"mount");
    check(exists("/mnt/sbin/launchd") && exists("/mnt/usr/sbin/asr") &&
          exists("/mnt/usr/local/bin/restored_external") && !exists("/mnt/Library"),"contents");
    check(!mkdir("/mnt/Library",0755) && !mkdir("/mnt/Library/LaunchDaemons",0755),"jobs");
#if defined(A1_MEDIA)
#include "media-job.h"
#elif defined(A1_SCRATCH)
#ifdef A1_DIRECT
    job("scratch","<string>/bin/bash</string><string>-c</string><string>"
#else
    job("scratch","<string>/bin/sh</string><string>-c</string><string>"
#endif
        "test -b /dev/md0 || exit 70; "
        "test -b /dev/disk0 || exit 71; "
        "test -c /dev/rdisk0 || exit 72; "
        "test ! -e /dev/disk1 || exit 73; "
        "test \"$(/bin/dd if=/dev/rdisk0 bs=512 count=1)\" = A1-Rockintosh-TEST-ONLY-20261230 || exit 74; "
        "echo A1SCRATCH-tag; "
        "/sbin/newfs_apfs -v A1Scratch /dev/rdisk0 || exit 75; "
        "echo A1SCRATCH-created; "
        "/sbin/fsck_apfs -n /dev/rdisk0 || exit 76; "
        "echo A1SCRATCH-checked"
        "</string>");
#else
    job("version","<string>/usr/bin/uname</string><string>-srm</string>");
    job("devices","<string>/bin/ls</string><string>-l</string><string>/dev/console</string>"
        "<string>/dev/md0</string><string>/dev/disk0</string><string>/dev/disk1</string>");
#endif
    check(!umount("/mnt"),"unmount");
    printf("A1HFS unmounted\n");
    finish();
}
