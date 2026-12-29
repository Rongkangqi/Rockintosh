"""Run the generated driver's detection, transfer-count and backoff paths on the build host."""
from pathlib import Path
import argparse
import subprocess
import tempfile

from fix_fts import IDENTIFY, RECOVER

PREFIX = r'''
#include <assert.h>
#include <errno.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
typedef unsigned char u8;
#define FTS_CHIP_TYPE_MAPPING {{0x82,0x01}}
#define FTS_REG_CHIP_ID 0xa3
#define FTS_REG_CHIP_ID2 0x9f
#define FTS_CHIP_IDC 1
#define FTS_HID_SUPPORTTED 0
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define module_param_named(name,var,type,mode)
#define I2C_M_RD 1
#define I2C_RETRY_NUMBER 3
#define mutex_lock(a) ((void)0)
#define mutex_unlock(a) ((void)0)
struct i2c_client { int addr,adapter; };
struct i2c_msg { unsigned addr,flags,len; char *buf; };
struct ft_chip_t { u8 chip_idh, chip_idl; };
struct fts_ts_data {
    struct i2c_client *client;
    struct { int is_incell,hid_supported; struct ft_chip_t ids; } ic_info;
    unsigned a1_errors;
    int touchs;
};
static int delay,reads,releases,mode;
static void fts_release_all_finger(void) {++releases;}
static void msleep(int n) {delay+=n;}
static void fts_reset_proc(int n) {assert(n==200);}
static int i2c_transfer(int bus,struct i2c_msg *m,int len) {
    assert(bus==4 && len==2 && m[0].addr==0x38 && m[1].addr==0x38);
    assert(!m[0].flags && m[0].len==1 && m[1].flags==I2C_M_RD && m[1].len==1);
    u8 reg=(u8)m[0].buf[0];
    assert(reg==0xa3 || reg==0x9f);
    ++reads;
    if (mode==1 || (mode==4 && reads<=3)) return -ENXIO;
    if (mode==2) return 1;
    m[1].buf[0]=(reg==0xa3 ? 0x82 : (mode==3?0xff:0x01));
    return 2;
}
'''

SUFFIX = r'''
int main(void) {
    struct i2c_client client={0x38,4};
    struct fts_ts_data ts={.client=&client,.touchs=1};
    int expected[]={0,-ENXIO,-EIO,-ENODEV,0};
    int n[]={2,15,15,10,5};
    for (mode=0; mode<5; ++mode) {
        reads=delay=0;
        a1_fts_status=fts_get_ic_information(&ts);
        assert(a1_fts_status==expected[mode] && reads==n[mode]);
        if (!a1_fts_status)
            assert(ts.ic_info.ids.chip_idh==0x82 && ts.ic_info.ids.chip_idl==1);
    }
    delay=0;
    for (int i=0; i<5; ++i) recover(&ts,-EIO);
    assert(delay==100 && releases==0 && ts.touchs==1);
    for (int i=0; i<12; ++i) recover(&ts,-ENXIO);
    assert(delay==3100 && releases==1 && ts.touchs==0 && ts.a1_errors==6);
    recover(&ts,0);
    assert(ts.a1_errors==0);
    recover(&ts,-EIO);
    assert(delay==3120 && ts.a1_errors==1);
    puts("FTS simulation: match, NACK, short transfer, unknown ID, retry, release and recovery passed");
}
'''


def simulate(path):
    src = (path/'focaltech_i2c.c').read_text()
    core = (path/'focaltech_core.c').read_text()
    if IDENTIFY not in core or RECOVER not in core:
        raise ValueError('wrong driver')
    read = src[src.index('int fts_i2c_read('):].split('\n}',1)[0]+'\n}\n'
    reg = src[src.index('int fts_i2c_read_reg('):].split('\n}',1)[0]+'\n}\n'
    body = PREFIX+read+reg+IDENTIFY+'static void recover(struct fts_ts_data *ts_data, int ret) {'+RECOVER+'}\n'+SUFFIX
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        exe = str(Path(tmp).resolve()/'simulate')
        subprocess.run(['/usr/bin/gcc','-std=gnu11','-Werror','-Wall','-Wextra','-Wno-pointer-sign',
                        '-x','c','-','-o',exe],input=body,text=True,check=True)
        subprocess.run([exe],check=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('driver',type=Path)
    simulate(p.parse_args().driver)
