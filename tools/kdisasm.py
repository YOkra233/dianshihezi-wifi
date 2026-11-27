
import subprocess, bisect, re, sys, os

OD   = r'E:\program\deepseek\A-deep-tool\ndk\ndk-r27c\android-ndk-r27c\toolchains\llvm\prebuilt\windows-x86_64\bin\llvm-objdump.exe'
WORK = r'E:\program\deepseek\dianshihezi\fw\work'
KS   = r'E:\program\deepseek\dianshihezi\fw\device\kallsyms2.txt'
KIMG_BASE = 0xffffff8008080000   # PE address 0 == this VA
TEXT_VA   = 0xffffff8008081000   # .text VA inside PE = 0x1000

syms=[]
for line in open(KS, encoding='utf-8', errors='replace'):
    p=line.split()
    if len(p)>=3:
        try: a=int(p[0],16)
        except: continue
        syms.append((a,p[1],p[2]))
syms.sort(); addrs=[s[0] for s in syms]
def lookup(a):
    i=bisect.bisect_right(addrs,a)-1
    if i<0: return None
    return syms[i]

def disasm(pe, va_start, va_end):
    s = va_start - KIMG_BASE
    e = va_end - KIMG_BASE
    out = subprocess.run([OD,'-d','--triple=aarch64','--start-address=%#x'%s,'--stop-address=%#x'%e,pe],
                         capture_output=True,text=True).stdout
    insns=[]
    for L in out.splitlines():
        m = re.match(r'\s*([0-9a-f]+):\s+([0-9a-f]{8})\s+(.*)$', L)
        if m: insns.append((int(m.group(1),16), int(m.group(2),16), m.group(3).strip()))
    return insns

def annotate(pe, va_start, va_end):
    out=[]
    for paddr,w,t in disasm(pe, va_start, va_end):
        va = paddr + KIMG_BASE
        note=''
        parts=t.split(None,1); op=parts[0]; operand=parts[1] if len(parts)>1 else ''
        if op.startswith('b') or op.startswith('cb') or op.startswith('tb'):
            m=re.match(r'0x([0-9a-f]+)', operand)
            if m:
                tva = int(m.group(1),16) + KIMG_BASE
                s=lookup(tva)
                if s:
                    d=tva-s[0]
                    note='   ; '+(s[2] if d==0 else '%s+0x%x'%(s[2],d))
        out.append('%08x: %08x  %-44s%s'%(va,w,t,note))
    return out

if __name__=='__main__':
    tag=sys.argv[1]; a=int(sys.argv[2],16); b=int(sys.argv[3],16)
    for L in annotate(os.path.join(WORK,tag+'.pe.bin'),a,b): print(L)
