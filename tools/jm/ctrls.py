import sys,re as _re
from jmlib import *
va=int(sys.argv[1],16); n=int(sys.argv[2]) if len(sys.argv)>2 else 2500
ins=dis(va,n)
cur=None
for k,i in enumerate(ins):
    if i.mnemonic=='ret' and k>50 and False: break
    m=_re.match(r'0x([0-9a-f]+)$',i.op_str)
    if i.mnemonic=='push' and m:
        s=cstr(int(m.group(1),16),64)
        if s and len(s)>=3 and s.upper()==s or (s and s.startswith(('LBL','BTN','LB_','PB_','CB_','SLI','LBL','lbl'))):
            cur=s; 
            # look ahead for add reg, imm or lea
            for j in ins[k+1:k+14]:
                mm=_re.match(r'(e[a-z]{2}), (0x[0-9a-f]+)$',j.op_str)
                if j.mnemonic=='add' and mm and int(mm.group(2),16)>0x40:
                    print('%08x %-22s +%s'%(i.address,s,mm.group(2)));break
                if j.mnemonic=='lea' and _re.search(r'\[e[a-z]{2} \+ 0x[0-9a-f]+\]',j.op_str) and 'ebp' not in j.op_str:
                    print('%08x %-22s lea %s'%(i.address,s,j.op_str));break
                if j.mnemonic=='call' : pass
