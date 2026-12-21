from jmlib import *
from vt import vtname
import re as _re
ins=dis(0x7be4c0,3000)
# find end by ret
lastcall=None; res=[]
for i in ins:
    if i.mnemonic=='call':
        try: lastcall=int(i.op_str,16)
        except: pass
    m=_re.match(r'dword ptr \[(e[a-z]{2}) \+ (0x[0-9a-f]+)\], (e[a-z]{2})$',i.op_str)
    if i.mnemonic=='mov' and m and int(m.group(2),16)<0x200 and m.group(1)!='ebp' and lastcall:
        # vtable of ctor
        vn=None
        for j in dis(lastcall,60):
            mm=_re.match(r'dword ptr \[e[a-z]{2}\], (0x[0-9a-f]+)$',j.op_str)
            if j.mnemonic=='mov' and mm and 0x986000<int(mm.group(1),16)<0xa20000:
                vn=vtname(int(mm.group(1),16));break
        res.append((hex(i.address),m.group(2),hex(lastcall),vn))
    if i.mnemonic=='ret': break
for r in res: print(r)
