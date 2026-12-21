import pefile, capstone, struct, sys, re, pickle, os
EXE="C:/Users/there/AppData/Local/Claude-Data/claude_pzs8sxrjxfjjc/scratch-workspaces/43efe08a-276e-41bd-b510-a592a5793cb5/0ccc0014-8b87-4cc8-ab5c-6fb02d417754/scratch-2026-12-19-83deef/analysis/swkotor2.exe"
raw=open(EXE,'rb').read()
pe=pefile.PE(data=raw)
B=pe.OPTIONAL_HEADER.ImageBase
secs=[(s.Name.rstrip(b'\0').decode(),B+s.VirtualAddress,s.Misc_VirtualSize,s.PointerToRawData,s.SizeOfRawData) for s in pe.sections]
def sec(va):
    for n,v,vs,po,ps in secs:
        if v<=va<v+max(vs,ps): return n
def off(va):
    for n,v,vs,po,ps in secs:
        if v<=va<v+ps: return po+va-v
def rb(va,n):
    o=off(va); return raw[o:o+n] if o is not None else b'\0'*n
def u32(va): return struct.unpack('<I',rb(va,4))[0]
def cstr(va,mx=100):
    b=rb(va,mx); e=b.find(b'\0'); b=b[:e if e>=0 else mx]
    return b.decode('latin1') if b and all(32<=c<127 for c in b) else None
text=[s for s in secs if s[0]=='.text'][0]
TB=text[1]; TD=raw[text[3]:text[3]+text[4]]
md=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_32); md.detail=False
def dis(va,n=40,maxbytes=None):
    out=[]
    d=rb(va,maxbytes or n*8)
    for i in md.disasm(d,va):
        out.append(i)
        if len(out)>=n: break
    return out
def show(va,n=40,stop_ret=False):
    for i in dis(va,n):
        ann=''
        for m in re.finditer(r'0x[0-9a-f]{5,8}',i.op_str):
            v=int(m.group(),16)
            if sec(v) in('.rdata','.data'):
                s=cstr(v)
                if s: ann+='  ; "%s"'%s
        print('%08x  %-6s %s%s'%(i.address,i.mnemonic,i.op_str,ann))
        if stop_ret and i.mnemonic=='ret': break
_all=None
def alli():
    global _all
    if _all is None:
        p='C:/Users/there/AppData/Local/Temp/claude/s/540654727867/scratchpad/dis.pkl'
        if os.path.exists(p): _all=pickle.load(open(p,'rb'))
        else:
            _all=[]; o=0
            while o<len(TD):
                n=0
                for i in md.disasm(TD[o:],TB+o):
                    _all.append((i.address,i.mnemonic,i.op_str,i.size)); n=i.address+i.size-TB-o+o if False else (i.address+i.size-TB)
                if n<=o: n=o+1
                o=n
            os.makedirs(os.path.dirname(p),exist_ok=True); pickle.dump(_all,open(p,'wb'))
    return _all
def find_str(pat):
    r=[]
    for m in re.finditer(pat.encode(),raw):
        o=m.start()
        for n,v,vs,po,ps in secs:
            if po<=o<po+ps: r.append((v+o-po,cstr(v+o-po,200)))
    return r
def xrefs(va):
    h='0x%x'%va
    return [a for a,m,o,s in alli() if h in o]
def func_start(va):
    # walk back to prior ret/int3 padding
    d=alli(); 
    import bisect
    ad=[x[0] for x in d]; k=bisect.bisect_right(ad,va)-1
    while k>0:
        if d[k-1][1] in('ret','int3') or (d[k-1][1]=='ret'): break
        k-=1
    return d[k][0]
def callers(fn):
    h='0x%x'%fn
    return [a for a,m,o,s in alli() if m=='call' and o==h]
if __name__=='__main__':
    cmd=sys.argv[1]
    if cmd=='str':
        for va,s in find_str(sys.argv[2]):
            xs=xrefs(va)
            print(hex(va),s,[hex(x) for x in xs][:8],[hex(func_start(x)) for x in xs][:8])
    elif cmd=='dis': show(int(sys.argv[2],16),int(sys.argv[3]) if len(sys.argv)>3 else 40)
    elif cmd=='callers': print([hex(x) for x in callers(int(sys.argv[2],16))])
    elif cmd=='xref':
        print([hex(x) for x in xrefs(int(sys.argv[2],16))])

def showr(lo,hi):
    for a,m,o,s in alli():
        if lo<=a<hi:
            ann=''
            for mm in re.finditer(r'0x[0-9a-f]{5,8}',o):
                v=int(mm.group(),16)
                if sec(v) in('.rdata','.data'):
                    t=cstr(v)
                    if t: ann+='  ; "%s"'%t
            print('%08x  %-6s %s%s'%(a,m,o,ann))
