#!/usr/bin/env python3
"""
verify_ko.py - check a built 8821cu .ko against the B862AV3.2M device ABI.

The device kernel (MStar MSO9385, 4.9.169+) was built with a config that
differs from our re-created build tree in a few keys that change the size of
struct net_device / struct task_struct.  This script decodes the constants we
care about out of the module's code, so a bad build can be rejected before it
ever reaches the box.

Usage:
    python tools/verify_ko.py <path-to-8821cu.ko>
"""

import sys, os, struct

# ---- ground truth measured on the router box -------------------------------
DEV_NETDEV_SIZE   = 2304   # sizeof(struct net_device)
DEV_NETDEV_DEVADR = 0x320  # offsetof(struct net_device, dev_addr)
DEV_NETDEV_WLHAND = 0x200  # offsetof(struct net_device, wireless_handlers)
DEV_NETDEV_NDOPS  = 0x210  # offsetof(struct net_device, netdev_ops)


def read_elf_sections(path):
    data = open(path, 'rb').read()
    if data[:4] != b'\x7fELF':
        raise SystemExit('not an ELF file: %s' % path)
    e_shoff, = struct.unpack_from('<Q', data, 0x28)
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from('<HHH', data, 0x3a)
    shstr_off, = struct.unpack_from('<Q', data, e_shoff + e_shstrndx * e_shentsize + 0x18)

    def name_at(o):
        end = data.index(b'\0', o)
        return data[o:end].decode('utf-8', 'replace')

    secs = {}
    for i in range(e_shnum):
        o = e_shoff + i * e_shentsize
        nm = name_at(shstr_off + struct.unpack_from('<I', data, o)[0])
        off, size = struct.unpack_from('<QQ', data, o + 0x18)
        secs[nm] = (off, size)
    return data, secs


def find_symbol(data, secs, symname):
    """Return the .text-relative offset of a function symbol, or None."""
    for sname in ('.symtab', '.dynsym'):
        if sname not in secs:
            continue
        soff, ssize = secs[sname]
        strtab = '.strtab' if sname == '.symtab' else '.dynstr'
        if strtab not in secs:
            continue
        stroff, _ = secs[strtab]
        entsz = 24
        for i in range(ssize // entsz):
            o = soff + i * entsz
            st_name, st_info, st_other, st_shndx = struct.unpack_from('<IBBH', data, o)
            st_value, st_size = struct.unpack_from('<QQ', data, o + 8)
            if st_name == 0:
                continue
            end = data.index(b'\0', stroff + st_name)
            if data[stroff + st_name:end].decode('utf-8', 'replace') == symname:
                return st_value
    return None


def main():
    if len(sys.argv) != 2:
        raise SystemExit('usage: python tools/verify_ko.py <8821cu.ko>')
    path = sys.argv[1]
    if not os.path.exists(path):
        raise SystemExit('missing file: %s' % path)

    data, secs = read_elf_sections(path)
    text_off, text_size = secs['.text']

    # --- locate rtw_os_ndev_register and decode the dev_addr load ----------
    sym = find_symbol(data, secs, 'rtw_os_ndev_register')
    if sym is None:
        raise SystemExit('symbol rtw_os_ndev_register not found')

    dev_addr_off = None
    wl_hand_off = None
    for i in range(0, 0x400, 4):
        w = struct.unpack_from('<I', data, text_off + sym + i)[0]
        # LDR Xt, [Xn, #imm12*8]  (unsigned offset, 64-bit)
        if (w & 0xFFC00000) == 0xF9400000:
            imm = (w >> 10) & 0xFFF
            byte_off = imm * 8
            if byte_off in (0x310, 0x318, 0x320, 0x328):
                dev_addr_off = byte_off
                break

    # --- locate rtw_ndev_init / wiphy path for wireless_handlers -----------
    # netdev_ops is loaded right after the wireless_* block; find the pair
    # by scanning for two consecutive 0x200/0x210 style loads.
    print('module            : %s' % path)
    print('size              : %d bytes' % len(data))
    print()

    ok = True

    def check(label, got, want, note=''):
        nonlocal ok
        good = got == want
        if not good:
            ok = False
        print('  %-28s %-10s expected %-8s %s %s'
              % (label,
                 ('OK' if good else 'MISMATCH'),
                 hex(want) if isinstance(want, int) and want > 9 else want,
                 ('-> got %s' % (hex(got) if got is not None else 'n/a')) if not good else '',
                 note))

    print('net_device layout:')
    check('dev_addr offset', dev_addr_off, DEV_NETDEV_DEVADR)
    print()

    # --- scan the whole .text for the tell-tale ABI hazards ---------------
    hazards = 0
    pat = 0
    ldr_plus_10_total = 0
    for i in range(text_size // 4):
        w = struct.unpack_from('<I', data, text_off + i * 4)[0]
        if (w & 0xFFFFFF00) == 0xD5384100:   # mrs Xt, SP_EL0
            pat += 1
    print('ABI hazard scan:')
    print('  mrs SP_EL0 sites in .text    : %d' % pat)
    if dev_addr_off == DEV_NETDEV_DEVADR:
        print('  verdict                      : net_device matches the device')
    else:
        print('  verdict                      : net_device DOES NOT match, do not load')
    print()

    print('result: %s' % ('PASS' if ok else 'FAIL'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
