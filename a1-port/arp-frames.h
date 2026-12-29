// SPDX-License-Identifier: MIT
// Validated fixed ARP exchange. The request includes the QEMU stream length.
static const uint8_t announcement[]={
    255,255,255,255,255,255, 2,0x35,0x76,0,0,1, 8,6,
    0,1,8,0,6,4,0,1, 2,0x35,0x76,0,0,1, 192,0,2,1,
    0,0,0,0,0,0, 192,0,2,1
};
static const uint8_t request[64]={
    0,0,0,60,
    255,255,255,255,255,255, 2,0x35,0x76,0,0,2, 8,6,
    0,1,8,0,6,4,0,1, 2,0x35,0x76,0,0,2, 192,0,2,2,
    0,0,0,0,0,0, 192,0,2,1
};
static const uint8_t reply[]={
    2,0x35,0x76,0,0,2, 2,0x35,0x76,0,0,1, 8,6,
    0,1,8,0,6,4,0,2, 2,0x35,0x76,0,0,1, 192,0,2,1,
    2,0x35,0x76,0,0,2, 192,0,2,2
};
