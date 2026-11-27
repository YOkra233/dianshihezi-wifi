
import struct, os
WORK = r'E:\program\deepseek\dianshihezi\fw\work'
HDR  = r'E:\program\deepseek\dianshihezi\fw\orig\kernel_body.bin'
hdr = bytearray(open(HDR,'rb').read(0x1000))
e = struct.unpack_from('<I', hdr, 0x3c)[0]
coff = e+4
machine, nsec, tds, psym, nsym, opthdr, chars = struct.unpack_from('<HHIIIHH', hdr, coff)
opt = coff+20
sec = opt+opthdr
# fix symbol table: none
struct.pack_into('<I', hdr, coff+8, 0)    # PointerToSymbolTable
struct.pack_into('<I', hdr, coff+12, 0)   # NumberOfSymbols

# find .text index
tid = None
for i in range(nsec):
    o = sec+i*40
    if hdr[o:o+8].rstrip(b'\x00') == b'.text': tid = i
print('text section index', tid)

for tag in ['dev','orig']:
    text = open(os.path.join(WORK, tag+'.text.bin'),'rb').read()
    n = len(text)
    h = bytearray(hdr)
    o = sec + tid*40
    struct.pack_into('<I', h, opt+56, (0x1000+n+0xFFF)&~0xFFF)  # SizeOfImage
    struct.pack_into('<I', h, o+8,  n)
    struct.pack_into('<I', h, o+12, 0x1000)
    struct.pack_into('<I', h, o+16, n)
    struct.pack_into('<I', h, o+20, 0x1000)
    out = os.path.join(WORK, tag+'.pe.bin')
    open(out,'wb').write(bytes(h)+text)
    print(tag,'->',out,'size',hex(0x1000+n))
