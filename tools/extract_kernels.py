
import struct, os, binascii
OUT = r'E:\program\deepseek\dianshihezi\fw\work'
os.makedirs(OUT, exist_ok=True)

def extract(bootimg, tag):
    d = open(bootimg,'rb').read()
    ks, ka, rs, ra, ss, sa, ta, ps, dts, _, name, cmd = struct.unpack_from('<IIIIIIIIII8s512s', d, 8)
    off = ps
    uimg = d[off:off+ks]
    print(f'--- {tag}: kernel_size={ks:#x} page={ps} ---')
    magic, hcrc, time, size, load, ep, dcrc, os_, arch, typ, comp = struct.unpack_from('>IIIIIIIBBBB', uimg, 0)
    print(f'  uImage magic={magic:#x} time={time} ({__import__("datetime").datetime.utcfromtimestamp(time)}) size={size:#x} load={load:#x} ep={ep:#x} comp={comp} arch={arch}')
    body = uimg[64:64+size]
    open(os.path.join(OUT, tag+'.uimg.bin'),'wb').write(body)
    # PE
    assert body[:2]==b'MZ'
    e = struct.unpack_from('<I', body, 0x3c)[0]
    coff = e+4
    mach, nsec, tds, psym, nsym, opthdr, chars = struct.unpack_from('<HHIIIHH', body, coff)
    sec = coff+20+opthdr
    text=None
    for i in range(nsec):
        o = sec+i*40
        nm = body[o:o+8].rstrip(b'\x00').decode()
        vsize, vaddr, rawsize, rawptr = struct.unpack_from('<IIII', body, o+8)
        print(f'   sec {nm} VA={vaddr:#x} VSize={vsize:#x} RawPtr={rawptr:#x} RawSize={rawsize:#x}')
        if nm=='.text':
            text = body[rawptr:rawptr+rawsize]
    open(os.path.join(OUT, tag+'.text.bin'),'wb').write(text)
    print('  text bytes', len(text))
    # version strings
    for pat in [b'Linux version 4.9.169', b'Fri May  5 11:31:10', b'4.9.169+']:
        i=body.find(pat)
        if i>=0:
            s=body[i:i+140].split(b'\x00')[0]
            print('  str@%#x: %s' % (i, s.decode('utf-8','replace')))

extract(r'E:\program\deepseek\dianshihezi\fw\device\boot.img','dev')
extract(r'E:\program\deepseek\dianshihezi\fw\orig\boot.img','orig')
