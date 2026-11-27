
# 回退完整同步，改为"已验证的精确组合"
import shutil, os, glob, re

K = r'E:\program\deepseek\A-deep-tool\kernel\src\linux-4.9.169'
baks = sorted(glob.glob(os.path.join(K, '.config.bak_before_fullsync_*')))
print('backups:', [os.path.basename(b) for b in baks])
if baks:
    shutil.copy2(baks[-1], os.path.join(K, '.config'))
    print('restored .config from', os.path.basename(baks[-1]))

# 删除 current.h shim（THREAD_INFO_IN_TASK 不使用）
cur = os.path.join(K, 'arch', 'arm64', 'include', 'asm', 'current.h')
if os.path.exists(cur):
    os.remove(cur)
    print('removed current.h shim')

cfg = os.path.join(K, '.config')
lines = open(cfg, encoding='utf-8', errors='replace').read().splitlines()
want = {'CONFIG_WIRELESS_EXT':'y','CONFIG_WEXT_PRIV':'y','CONFIG_CGROUP_BPF':'y','CONFIG_SOCK_CGROUP_DATA':'y'}
out=[]; seen=set()
for l in lines:
    s=l.strip()
    key=None
    if s.startswith('CONFIG_') and '=' in s: key=s.split('=',1)[0]
    elif s.startswith('# CONFIG_') and s.endswith(' is not set'): key=s[2:-11].strip()
    if key in ('CONFIG_THREAD_INFO_IN_TASK',):
        continue          # 必须关闭
    if key and key.startswith('CONFIG_CC_STACKPROTECTOR'):
        continue          # 必须关闭
    if key in want:
        if key in seen: continue
        seen.add(key)
        out.append('%s=%s' % (key, want[key]))
        continue
    out.append(l)
for k,v in want.items():
    if k not in seen: out.append('%s=%s' % (k,v))
out.append('CONFIG_CC_STACKPROTECTOR_NONE=y')
open(cfg,'w').write('\n'.join(out)+'\n')

print('\n=== 最终 .config 关键项 ===')
for l in open(cfg, encoding='utf-8', errors='replace').read().splitlines():
    if any(x in l for x in ['WIRELESS_EXT','WEXT_PRIV','CGROUP_BPF','SOCK_CGROUP_DATA',
                            'THREAD_INFO_IN_TASK','STACKPROTECTOR']):
        print('  ', l)
