
import os, re, shutil, time

K = r'E:\program\deepseek\A-deep-tool\kernel\src\linux-4.9.169'
cf = os.path.join(K, '.config')
raw = open(cf, encoding='utf-8', errors='replace').read()

defs=[]; autoc=[]; neg=[]
for line in raw.splitlines():
    s = line.strip()
    key = val = None
    if s.startswith('CONFIG_') and '=' in s:
        key, val = s.split('=',1)
    elif s.startswith('# CONFIG_') and s.endswith(' is not set'):
        key = s[2:-11].strip(); val = 'n'
    if not key: continue
    autoc.append('%s=%s' % (key, val))
    if val == 'y':        defs.append('#define %s 1' % key)
    elif val == 'm':      defs.append('#define %s_MODULE 1' % key)
    elif val.startswith('"'): defs.append('#define %s %s' % (key, val))
    elif re.fullmatch(r'-?\d+', val): defs.append('#define %s %s' % (key, val))
    elif val == 'n':      neg.append(key)
    else:                 defs.append('#define %s %s' % (key, val))

print('defines=%d  auto=%d  unset=%d' % (len(defs), len(autoc), len(neg)))

hdr = ['/* generated from .config (targeted sync) */', '#ifndef __LINUX_AUTOCONF_H', '#define __LINUX_AUTOCONF_H', '']
open(os.path.join(K,'include','generated','autoconf.h'),'w',newline='\n').write(
    '\n'.join(hdr+defs+['','#endif','']))
open(os.path.join(K,'include','config','auto.conf'),'w',newline='\n').write('\n'.join(autoc)+'\n')

print('\n=== 关键项 ===')
for k in ['CONFIG_WIRELESS_EXT','CONFIG_WEXT_PRIV','CONFIG_CGROUP_BPF','CONFIG_SOCK_CGROUP_DATA',
          'CONFIG_THREAD_INFO_IN_TASK','CONFIG_CC_STACKPROTECTOR','CONFIG_SOCK_CGROUP_DATA']:
    print('%-34s %s' % (k, 'DEFINED' if k in neg or ('#define %s ' % k) in open(os.path.join(K,'include','generated','autoconf.h')).read() else 'absent'))
print()
print('THREAD_INFO_IN_TASK set?', 'CONFIG_THREAD_INFO_IN_TASK' in neg)
