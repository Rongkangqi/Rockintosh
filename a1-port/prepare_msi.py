"""Optional GICv2m guest ABI on QEMU virt, inspired by Mohamed Mediouni's RFC v8 09/10.
https://www.mail-archive.com/qemu-devel%40nongnu.org/msg1226690.html
No change to the default MSI frame, interrupt range, guest firmware or kernel.
"""
from hashlib import sha256
from pathlib import Path
import sys

SOURCE = '4ee23402663ac5f4bf21f7e8a5bbf026c67b629cbf6ef614a431879aa53ffc54'


def adapt(source):
    if sha256(source).hexdigest() != SOURCE:
        raise ValueError("expected original QEMU 11.1.4 arm_gicv2m.c")
    text = source.decode()
    for match, replacement in [
        ('    uint32_t num_spi;', '    uint32_t num_spi;\n    bool apple_frame;'),
        ('        val |= s->num_spi;', '''        val |= s->num_spi;
        /* Apple virtual platform TYPER includes a frame-valid flag. */
        val |= s->apple_frame ? (UINT32_C(1) << 31) : 0;'''),
        ('    DEFINE_PROP_UINT32("base-spi",', '''    DEFINE_PROP_BOOL("x-apple-frame", ARMGICv2mState, apple_frame, false),
    DEFINE_PROP_UINT32("base-spi",''')
    ]:
        if text.count(match) != 1:
            raise ValueError("unexpected GICv2m source")
        text = text.replace(match, replacement)
    result = text.encode()
    if sha256(result).hexdigest() != '66de3ab4207681ad007cf968eb54c7f5b3497784abb6ca36d5d839b647259ddb':
        raise ValueError("unexpected compatibility output")
    return result


if __name__ == '__main__':
    path = Path(sys.argv[1]) / 'hw/intc/arm_gicv2m.c'
    data = adapt(path.read_bytes())
    path.write_bytes(data)
    print(sha256(data).hexdigest(), path.name)
