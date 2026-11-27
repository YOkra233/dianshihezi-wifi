
import gzip, re
dev = gzip.open(r'E:\program\deepseek\dianshihezi\fw\device\config.gz','rt',errors='replace').read().splitlines()
devcfg = {}
for l in dev:
    if l.startswith('CONFIG_') and '=' in l:
        k,v = l.split('=',1)
        devcfg[k]=v
    elif l.startswith('# CONFIG_') and l.endswith(' is not set'):
        devcfg[l[2:-11].strip()]='n'

path = r'E:\program\deepseek\A-deep-tool\kernel\src\linux-4.9.169\.config'
ours = open(path).read().splitlines()
ourset = set()
out=[]
for l in ours:
    if l.startswith('CONFIG_') and '=' in l:
        k,v=l.split('=',1)
        ourset.add(k)
    elif l.startswith('# CONFIG_') and l.endswith(' is not set'):
        ourset.add(l[2:-11].strip())
    out.append(l)

missing = [k for k in devcfg if k not in ourset]
print('config keys in device but NOT in our .config:', len(missing))
for k in sorted(missing)[:60]:
    print('  ', k, '=', devcfg[k])
