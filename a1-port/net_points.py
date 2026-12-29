"""Create private labels for public kernel and IONetworkingFamily entry counts."""
import argparse
from hashlib import sha256
from pathlib import Path
import struct

from handoff import check, inspect_kernel
from startup_map import commands, DIGEST

KERNEL = {
    '_IOKitBSDInit':'bsd_init', '_IOFindBSDRoot':'root_search',
    '_IOBSDMountChange':'mount_change', '_vfs_mount_at_path':'mount_path',
    '_vfs_rootvnode':'root_node','_vnode_open':'vnode_open','_vnode_lookup':'vnode_lookup',
    '_ifnet_allocate':'if_allocate', '_ifnet_allocate_extended':'if_allocate_ext',
    '_ifnet_attach':'if_attach', '_ifnet_attach_protocol':'if_protocol',
    '_ifnet_set_flags':'if_flags', '_ifnet_set_lladdr':'if_mac',
    '_ifnet_input':'if_input','_ifnet_input_extended':'if_input_ext',
    '_ifnet_output':'if_output','_ifnet_output_raw':'if_output_raw',
    '_ether_demux':'eth_demux','_ether_frameout':'eth_frameout',
    '_arp_ip_handle_input':'arp_in','_ifnet_event':'if_event',
    '_mbuf_pkthdr_setrcvif':'mbuf_rcvif'
}
NETWORK = {
    '__ZN14IONetworkStack5startEP9IOService':'stack_start',
    '__ZN14IONetworkStack18interfacePublishedEPvP9IOServiceP10IONotifier':'published',
    '__ZN14IONetworkStack22insertNetworkInterfaceEP18IONetworkInterface':'insert',
    '__ZN14IONetworkStack24registerNetworkInterfaceEP18IONetworkInterfacejb':'register',
    '__ZN14IONetworkStack28registerAllNetworkInterfacesEv':'register_all',
    '__ZN14IONetworkStack27attachNetworkInterfaceToBSDEP18IONetworkInterface':'attach_bsd',
    '__ZN14IONetworkStack26reserveInterfaceUnitNumberEP18IONetworkInterfacejbPb':'reserve',
    '__ZN14IONetworkStack13setPropertiesEP8OSObject':'properties',
    '__ZN19IONetworkController5startEP9IOService':'ctrl_start',
    '__ZN19IONetworkController15attachInterfaceEPP18IONetworkInterfaceb':'ctrl_attach',
    '__ZN19IONetworkController13setLinkStatusEjPK15IONetworkMediumyP6OSData':'link',
    '__ZN19IONetworkController6enableEP18IONetworkInterface':'ctrl_enable',
    '__ZN18IONetworkInterface4initEP19IONetworkController':'iface_init',
    '__ZN18IONetworkInterface21attachToDataLinkLayerEjPv':'iface_dl',
    '__ZN18IONetworkInterface9initIfnetEP5ifnet':'iface_ifnet',
    '__ZN19IOEthernetInterface21attachToDataLinkLayerEjPv':'eth_dl',
    '__ZN19IOEthernetInterface16enableControllerEP19IONetworkController':'eth_enable',
    '__ZN18IONetworkInterface11inputPacketEP6__mbufjjPv':'packet_in',
    '__ZN18IONetworkInterface15flushInputQueueEv':'flush',
    '__ZN18IONetworkInterface10inputEventEjPv':'event'
}


def generate(kc):
    check(len(kc)==81674240 and sha256(kc).hexdigest()==DIGEST,'unexpected kernel')
    inspect_kernel(kc)
    entries=[(v[32:].split(b'\0')[0],struct.unpack_from('<Q',v,16)[0])
             for tag,v in commands(kc,0) if tag==0x80000035]
    points={}
    for bundle,wanted in [(b'com.apple.kernel',KERNEL),(b'com.apple.iokit.IONetworkingFamily',NETWORK)]:
        (offset,)=[v for k,v in entries if k==bundle]
        cmds=list(commands(kc,offset))
        (sy,n,st,length),=[struct.unpack_from('<4I',v,8) for t,v in cmds if t==2]
        check(sy+16*n<=len(kc) and st+length<=len(kc),'symbol table bounds')
        strings=kc[st:st+length]
        sections=[]
        for t,v in cmds:
            if t!=0x19:
                continue
            count=struct.unpack_from('<I',v,64)[0]
            check(len(v)==72+count*80,'section table')
            sections.extend(struct.unpack_from('<16s16sQQ',v,72+i*80) for i in range(count))
        for i,typ,sec,_,pc in struct.iter_unpack('<IBBHQ',kc[sy:sy+16*n]):
            if typ!=15:
                continue
            name=strings[i:strings.index(0,i)].decode()
            if name not in wanted:
                continue
            check(0<sec<=len(sections),'invalid symbol')
            section,segment,base,size=sections[sec-1]
            check(section.rstrip(b'\0')==b'__text' and segment.rstrip(b'\0')==b'__TEXT_EXEC' and
                  pc%4==0 and base<=pc<base+size and pc not in points,'entry outside text')
            points[pc]=wanted[name]
    check(len(points)==len(KERNEL)+len(NETWORK) and set(points.values())==
          set(KERNEL.values())|set(NETWORK.values()),'missing entry')
    return ''.join(f'    {{0x{addr:x}ULL,"{name}",0,0,0}},\n' for addr,name in sorted(points.items())).encode()


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('kernel',type=Path)
    p.add_argument('header',type=Path)
    a=p.parse_args()
    labels=generate(a.kernel.read_bytes())
    a.header.write_bytes(labels)
    print(sha256(labels).hexdigest(),len(labels.splitlines()),'public API points')
