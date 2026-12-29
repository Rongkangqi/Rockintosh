"""Validate controller, graphics, Ethernet, sound and mode-switch evidence."""
import argparse
from hashlib import sha256
from pathlib import Path
import re

import check_devices as d
from handoff import check
import inventory

HERE = Path(__file__).resolve().parent


def ethernet(log):
    d.ordered(log,['eth0 speed=1000 duplex=full IPv4=link-local',
                   'echo bytes=1200 sent=4 received=4 neighbor_match=True',
                   'cleanup IPv4_addresses=0 IPv4_routes=0'])
    m = re.search(r'^rx_delta=(\d+) tx_delta=(\d+) errors_delta=0$',log,re.M)
    check(m and min(map(int,m.groups()))>=4,'insufficient packet count or link errors')


def bluetooth(log):
    d.ordered(log,['a1btusb.ko: OK','BT_RAM_CODE_MT7961_1_2_hdr.bin: OK',
                   'before usb=04ca:3802 driver=btusb hci0=DOWN',
                   'bound usb=04ca:3802 driver=a1btusb hci0=UP',
                   '01 01 10 00 0B 19 09 0B 46 00 11 23',
                   '01 03 20 00 FD FD 01 FF 0F 00 00 00',
                   'cleanup rc=0 driver=btusb tainted=0'])
    for tag,kind in [('RX','events'),('TX','commands')]:
        m = re.search(r'^\s*'+tag+r' bytes:\d+ acl:0 sco:0 '+kind+r':(\d+) errors:0$',log,re.M)
        check(m and int(m[1])>=2, 'missing clean HCI counters')


def links(log):
    d.ordered(log,['eth0 driver=rk_gmac-dwmac state=up carrier=1','eth0 speed=1000 duplex=full',
                   'eth1 driver=rk_gmac-dwmac state=down carrier=0',
                   'DSI-1 status=connected enabled=enabled',
                   'HDMI-A-1 status=disconnected enabled=disabled','HDMI-IN rk628-csi',
                   'power_present: 0\nno input power, ignore fallback timings'])


def pcm(log):
    d.ordered(log,['rockchipes8388 playback only, source /dev/zero', 'format: S16_LE',
                   'channels: 2', 'rate: 48000 ', 'state: RUNNING','state: RUNNING',
                   'aplay exit=0 playback=closed'])
    samples = list(map(int,re.findall(r'hw_ptr\s*:\s*(\d+)',log)))
    check(len(samples)==2 and 0<samples[0]<samples[1], 'PCM pointer did not advance')


def graphics(log):
    d.ordered(log,['GL_VENDOR:      ARM','GL_RENDERER:    Mali-G52','OpenGL ES 3.2',
                   '[build] use-vbo=true: Validation: Success',
                   '[texture] texture-filter=linear: Validation: Success',
                   '[shading] shading=phong: Validation: Success'])


def transitions(log):
    data,serial = log.split('[guest]\n',1)
    d.md0(serial)
    check('control limit=2 rc=124 EL2_EL1=1 EL1_EL1=0 EL1_EL0=3 EL0_EL1=3 EL0_SVC=3\n' in data,
          'EL0 control did not produce three returns and calls')
    m = re.search(r'^md0 limit=360 rc=124 EL2_EL1=(\d+) EL1_EL1=(\d+) EL1_EL0=(\d+) '
                  r'EL0_EL1=(\d+) EL0_SVC=(\d+)$',data,re.M)
    check(m,'incomplete md0 trace')
    startup,kernel,user,back,calls = map(int,m.groups())
    check(startup>0 and kernel>0 and calls<=back<=user and user-back<=1,'inconsistent mode counts')
    print(f'md0: {kernel} EL1 returns, {user} EL0 returns, {calls} user SVCs in 360 s.')
    return user,back,calls


def load(name):
    return (HERE/(name+'.log')).read_text(encoding='utf8')


def hdmi_disconnected(log):
    lines=['edid_blocks=2 checksums=2 first_dtd=1920x1080 pixel_khz=148500 cta_video=7 cta_audio=1',
           'cta_vic4=1 cta_vic16=1',
           'power=0 query=640x480 pixel_hz=25175000 interlaced=0']
    for size in ('1280x720','1920x1080'):
        lines.append('try_nv12='+size+' returned=64x64 nv12=1 planes=1 stride=64 bytes=6144')
    lines.extend(['power_again=0 stable=1 active_unchanged=1 candidate_720p=0 candidate_1080p=0',
                  'exit=3'])
    check(log.splitlines()==lines*2,'RK628 no-source checks')


def verify(build=None):
    hdmi_disconnected(load('hdmi-input'))
    if build:
        check(sha256((build/'hdmi-input.elf').read_bytes()).hexdigest() ==
              '6bc09095f944d4bc81291e76b8128ab763070d4dcb1fd929674ca2efc55e5ad4','RK628 input probe')
    print('RK628 HDMI-IN: EDID, absent power, rejected fallback modes and unchanged format verified')
    for name in ('ethernet','ethernet2'):
        ethernet(load(name))
    for name in ('bt-first','bt'):
        bluetooth(load(name))
    links(load('pcm'))
    links(load('gpu'))
    pcm(load('pcm'))
    graphics(load('gpu'))
    check(sha256((HERE/'bt.sha').read_bytes()).hexdigest() ==
          '567a3f36a754a8b47ad164ecf5582663143ca986bb32d760e5c238c844a93ceb','BT manifest')
    if build:
        check(sha256((build/'transitions.bin').read_bytes()).hexdigest() ==
              'df7367c29e0693aef42404ab176d4b2aa11a4030c238b3f41b08d2a50be315d8','EL0 control')
    d.ordered(load('inventory'),['APFS SHA256 '+inventory.recovery.IMG_SHA256] +
              [f'listed /{path} bytes={size}' for path,size in inventory.PRESENT.items()] +
              [f'no exact basename {name}' for name in inventory.ABSENT])
    transitions(load('transitions'))
    print('Host only: Ethernet, Bluetooth HCI, silent PCM and three GLES checks passed.')


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('kind',nargs='?',choices=['ethernet','bluetooth','pcm','graphics','transitions'])
    p.add_argument('path',nargs='?',type=Path)
    a = p.parse_args()
    if bool(a.path)!=bool(a.kind):
        p.error('expected kind and path')
    if a.kind=='transitions':
        data=''
        for phase,limit in [('control',2),('md0',360)]:
            rc=(a.path/(phase+'.rc')).read_text().strip()
            data+=f'{phase} limit={limit} rc={rc} '+(a.path/(phase+'.counts')).read_text()
        transitions(data+'[guest]\n'+(a.path/'guest.serial').read_text(errors='replace'))
    elif a.kind:
        {'ethernet':ethernet,'bluetooth':bluetooth,'pcm':pcm,'graphics':graphics}[a.kind](
            a.path.read_text(encoding='utf-8-sig'))
        print(a.kind,'OK')
    else:
        verify()
