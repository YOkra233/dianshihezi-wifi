
import gzip, os
dev = gzip.open(r'E:\program\deepseek\dianshihezi\fw\device\config.gz','rt',errors='replace').read().splitlines()
devcfg={}
for l in dev:
    if l.startswith('CONFIG_') and '=' in l:
        k,v=l.split('=',1); devcfg[k]=v
    elif l.startswith('# CONFIG_') and l.endswith(' is not set'):
        devcfg[l[2:-11].strip()]='n'

path = r'E:\program\deepseek\A-deep-tool\kernel\src\linux-4.9.169\.config'
ours={}
for l in open(path, encoding='utf-8', errors='replace').read().splitlines():
    if l.startswith('CONFIG_') and '=' in l:
        k,v=l.split('=',1); ours[k]=v
    elif l.startswith('# CONFIG_') and l.endswith(' is not set'):
        ours[l[2:-11].strip()]='n'

common = set(devcfg) & set(ours)
diff = [(k, devcfg[k], ours[k]) for k in common if devcfg[k]!=ours[k]]
print('device keys: %d, our keys: %d, common: %d' % (len(devcfg), len(ours), len(common)))
print('VALUE DIFFERENCES: %d' % len(diff))
print()
for k,a,b in sorted(diff)[:80]:
    print('  %-40s device=%-12s ours=%s' % (k, a, b))
