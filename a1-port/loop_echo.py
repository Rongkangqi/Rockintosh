"""Echo test over the one verified link-local connection of Test-A1Ethernet.ps1."""
from hashlib import sha256
from ipaddress import IPv4Address
import socket
import struct
import sys

SIZES=(60,95,142,1472)*80


def checksum(data):
    if len(data)%2:
        data+=b'\0'
    acc=sum(v for v, in struct.iter_unpack('!H',data))
    while acc>>16:
        acc=(acc&65535)+(acc>>16)
    return acc^65535


def frame(seq,reply=False,ident=None,flags=0):
    if seq not in range(1,len(SIZES)+1) or flags not in (0,0x4000):
        raise ValueError('sequence or fragment')
    size=SIZES[seq-1]
    start=bytes.fromhex('0235760000')
    src,dst=(b'\1',b'\2') if reply else (b'\2',b'\1')
    eth=start+dst+start+src+b'\x08\0'
    pair=b'\xc0\0\2'+src+b'\xc0\0\2'+dst
    ip=struct.pack('!BBHHHBBH',69,0,size-14,seq if ident is None else ident,flags,64,1,0)+pair
    icmp=struct.pack('!BBHHH',0 if reply else 8,0,0,0x3576,seq)
    icmp+=bytes((i+31*seq)%256 for i in range(42,size))
    return (eth+ip[:10]+struct.pack('!H',checksum(ip))+ip[12:]+
            icmp[:2]+struct.pack('!H',checksum(icmp))+icmp[4:])


def verify_reply(seq,packet):
    if len(packet)!=SIZES[seq-1] or packet!=frame(seq,True,*struct.unpack('!HH',packet[18:22])):
        raise ValueError('bad reply')


def exchange(local,remote):
    if local==remote or not all(IPv4Address(v).is_link_local for v in (local,remote)):
        raise ValueError('direct connection only')
    rx,tx=sha256(),sha256()
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
        s.settimeout(3)
        s.bind((local,51377))
        s.connect((remote,51376))
        bad=bytearray(frame(1))
        bad[-1]^=1
        if s.send(bad)!=60:
            raise OSError('negative control')
        for seq in range(1,len(SIZES)+1):
            request=frame(seq)
            if s.send(request)!=len(request):
                raise OSError('short datagram')
            response=s.recv(1500)
            verify_reply(seq,response)
            tx.update(request)
            rx.update(response)
    print('echo sent=320 replies=320 rejected_control=1 bytes_each=%d'%sum(SIZES))
    print('requests='+tx.hexdigest())
    print('responses='+rx.hexdigest())


if __name__=='__main__':
    exchange(*sys.argv[1:])
