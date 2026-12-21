"""RTTI map: class name -> vtable VAs. usage: rtti.py [substr]   (also importable: classes(), vt_name(va))"""
import re,struct,sys,pefile
P=r"C:/Users/there/AppData/Local/Claude-Data/claude_pzs8sxrjxfjjc/scratch-workspaces/43efe08a-276e-41bd-b510-a592a5793cb5/0ccc0014-8b87-4cc8-ab5c-6fb02d417754/scratch-2026-12-19-83deef/analysis/swkotor2.exe"
pe=pefile.PE(P); base=pe.OPTIONAL_HEADER.ImageBase
raw=open(P,"rb").read()
secs=[(s.VirtualAddress+base,s.Misc_VirtualSize,s.PointerToRawData,s.SizeOfRawData,s.Name) for s in pe.sections]
def va2off(va):
    for v,vs,po,rs,n in secs:
        if v<=va<v+min(vs,rs) or (v<=va<v+vs and va-v<rs): return po+va-v
def u32(va):
    o=va2off(va); return struct.unpack_from("<I",raw,o)[0] if o is not None else None
td={}  # typedesc va -> name
for m in re.finditer(rb"\.\?AV[^\0]+\0",raw):
    # type_info: vptr, spare, name ; name starts at +8
    off=m.start()-8
    va=None
    for v,vs,po,rs,n in secs:
        if po<=off<po+rs: va=v+off-po
    if va: td[va]=m.group()[:-1].decode()
# COLs: signature 0, offset, cdoffset, typedesc va, hierarchy va
vt={}
col={}
for v,vs,po,rs,n in secs:
    if n.startswith(b".rdata") or n.startswith(b".data"):
        d=raw[po:po+rs]
        for i in range(0,len(d)-20,4):
            sig,off,cd,t,h=struct.unpack_from("<IIIII",d,i)
            if sig==0 and t in td and v<=h<v+vs: col[v+i]=(td[t],off)
for v,vs,po,rs,n in secs:
    if n.startswith(b".rdata"):
        d=raw[po:po+rs]
        for i in range(0,len(d)-4,4):
            x=struct.unpack_from("<I",d,i)[0]
            if x in col: vt.setdefault(col[x][0],[]).append(v+i+4)
def classes(): return vt
if __name__=="__main__":
    q=sys.argv[1] if len(sys.argv)>1 else ""
    for k in sorted(vt):
        if q.lower() in k.lower(): print(k,[hex(x) for x in vt[k]])
