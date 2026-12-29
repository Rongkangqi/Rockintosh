"""Validate two offline, passive MT7921E and a1btusb overlap tests."""
import argparse
from hashlib import sha256
from pathlib import Path
import re

from handoff import check

BASE=Path(__file__).resolve().parent
ORDERS=('bt-first','wifi-first')
REPLY=('01 01 10 00 0B 19 09 0B 46 00 11 23','01 03 20 00 FD FD 01 FF 0F 00 00 00')
DOWN='restored wlan=unbound bt=btusb-down firmware=default tainted=0 eth0=carrier'


def manifest():
    lines=[]
    for name in ('wlan/run-mt7921.sh','bt/run-bt.sh','run-combo.sh'):
        raw=(BASE/Path(name).name).read_bytes().replace(b'\r\n',b'\n')
        lines.append(sha256(raw).hexdigest()+'  '+name)
    for d,m in [('wlan','mt7921.sha'),('bt','bt.sha')]:
        lines.extend(t.replace('  ','  '+d+'/mediatek/') for t in
                     (BASE/m).read_text(encoding='ascii').splitlines())
    check((BASE/'combo.sha').read_text(encoding='ascii').splitlines()==lines,'radio artifact set')


def parse(raw,order):
    """Exact field allowlist to keep any unscreened output out of release logs."""
    check(order in ORDERS,'unknown driver order')
    lines=iter(raw.splitlines())

    def take(expected):
        check(next(lines,None)==expected,'missing or unexpected radio line')

    def fields(pattern):
        m=re.fullmatch(pattern,next(lines,''))
        check(m,'unexpected radio fields')
        return tuple(map(int,m.groups()))

    def ok(name):
        for row in (BASE/name).read_text(encoding='ascii').splitlines():
            take(row.split('  ')[1]+': OK')

    def wifi_start():
        ok('mt7921.sha')
        for n in ('mt76','mt76-connac-lib','mt7921-common','mt7921e'):
            take('loaded '+n)
        take('driver=mt7921e interface=wlp1s0')
        take('\ttype managed')
        fields(r'\twiphy [0-9]+')
        fields(r'\ttxpower [0-9]+\.[0-9]+ dBm')
        take('Not connected.')

    def bt_start():
        ok('bt.sha')
        take('before usb=04ca:3802 driver=btusb hci0=DOWN')
        take('bound usb=04ca:3802 driver=a1btusb hci0=UP')
        for s in REPLY: take(s)

    def bands(counts):
        n,low,high=counts
        check(min(low,high)>0 and low+high<=n,'dual band BSS counts')

    def wifi_stop():
        take('Not connected.')
        take('wifi return=unassociated')
        bands(fields(r'passive scan completed, BSS=(\d+) 2GHz=(\d+) 5GHz=(\d+)'))
        take('Not connected.')
        take('cleanup rc=0 tainted=0')

    def bt_stop():
        for s in REPLY: take(s)
        received,events=fields(r'\tRX bytes:(\d+) acl:0 sco:0 events:(\d+) errors:0')
        sent,calls=fields(r'\tTX bytes:(\d+) acl:0 sco:0 commands:(\d+) errors:0')
        check(min(received,sent)>0 and events==calls>=16,'controller counters')
        take('cleanup rc=0 driver=btusb tainted=0')

    take('order='+order)
    stages=[(bt_start,bt_stop),(wifi_start,wifi_stop)]
    if order=='wifi-first': stages.reverse()
    for start,stop in stages: start()
    take('both wifi=mt7921e bt=a1btusb')
    scans=[]
    for i in (1,2):
        no,duration,begin,end=fields(r'round=(\d+) duration_us=(\d+) begin_us=(\d+) end_us=(\d+) hci=6')
        check(no==i and 0<=begin<end<duration<=25000000,'scan interval or order')
        counts=fields(r'scan bss=(\d+) low=(\d+) high=(\d+)')
        bands(counts)
        scans.append((duration,begin,end,*counts))
    take('radio queries=12 paired=0 joined=0')
    for start,stop in reversed(stages): stop()
    take(DOWN)
    check(next(lines,None) is None,'trailing output')
    return scans


def verify(folder=BASE):
    manifest()
    for mode in ORDERS:
        text=(folder/('combo-'+mode+'.log')).read_text(encoding='ascii')
        parse(text,mode)
    print('A1 MT7921E + a1btusb: both load orders, 4 passive scans, 24 local HCI queries')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--logs',type=Path,default=BASE)
    verify(p.parse_args().logs)
