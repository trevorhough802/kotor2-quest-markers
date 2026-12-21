"""usage: ctormap.py <func_va>  : list 'call ctor -> store [this+off]' pairs in a function, naming ctor classes via RTTI"""
import sys,re; sys.path.insert(0,"re")
import kre, rtti
vts={}
for n,l in rtti.vt.items():
    for v in l: vts[v]=n[4:].rstrip("@")
ctorname={}
cur=None;last=None
for a,sz,m,o,b in kre.INS:
    if m=="push" and o=="ebp": 
        if cur is not None and last: ctorname[cur]=last
        cur=a;last=None
    mm=re.match(r"dword ptr \[e[a-d]x\], 0x([0-9a-f]+)$",o)
    if m=="mov" and mm and int(mm.group(1),16) in vts: last=vts[int(mm.group(1),16)]
def run(fn,span=4000):
    k=kre.IDX[fn]; pend=None
    for i in range(k,k+span):
        a,sz,m,o,b=kre.INS[i]
        if i>k and m=="push" and o=="ebp": break
        if m=="call":
            t=int(o,16) if o.startswith("0x") else None
            if t in ctorname: pend=(a,ctorname[t])
        mm=re.match(r"dword ptr \[(e[a-d]x) \+ (0x[0-9a-f]+)\], e[a-d]x$",o)
        if m=="mov" and mm and pend and a-pend[0]<60:
            print("%08x new %-34s -> [obj+%s]"%(pend[0],pend[1],mm.group(2))); pend=None
if __name__=="__main__": run(int(sys.argv[1],16))
