"""An opt-in diagnostic build. Report a receive backpressure decision without payloads."""
from pathlib import Path
from hashlib import sha256
import sys

SOURCE='f6fb62a4e69e69cc4756136f333ad72276ca8521778a2821221032994d6a80f6'
SITE=b'    if (!virtio_net_has_buffers(q, size + n->guest_hdr_len - n->host_hdr_len)) {\n'


def adapt(source):
    if sha256(source).hexdigest()!=SOURCE or source.count(SITE)!=1:
        raise ValueError('expected original QEMU 11.1.4 virtio-net.c')
    return source.replace(SITE,SITE+b'        fprintf(stderr, "A1RX no_buffers\\n");\n')


if __name__=='__main__':
    p=Path(sys.argv[1])/'hw/net/virtio-net.c'
    data=adapt(p.read_bytes())
    p.write_bytes(data)
    print(sha256(data).hexdigest(),p.name)
