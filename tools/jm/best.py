import sys,json
from jmlib import *
from mkaob import mk
def best(va,maxfunc=400):
    ins=dis(va,maxfunc)
    starts=[i.address for i in ins]
    for L in (28,36,48,64,80,110):
        for s in starts[:60]:
            if s+L>va+len(ins)*8: break
            p=mk(s,L)
            if p.count('??')>len(p.split())*0.45: continue
            if len(p.split())<20: continue
            r=aob_count(p)
            if len(r)==1:
                return p,s,r
    return None
if __name__=='__main__':
    for a in sys.argv[1:]:
        va=int(a,16); r=best(va)
        if r: print(hex(va),'AOB@+0x%x'%(r[1]-va),'matches',[hex(x) for x in r[2]]); print('  ',r[0])
        else: print(hex(va),'NONE')
