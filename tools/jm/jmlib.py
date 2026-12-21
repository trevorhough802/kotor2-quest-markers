import pefile, capstone, re, sys, struct, pickle, os
EXE=r"C:/Users/there/AppData/Local/Claude-Data/claude_pzs8sxrjxfjjc/scratch-workspaces/43efe08a-276e-41bd-b510-a592a5793cb5/0ccc0014-8b87-4cc8-ab5c-6fb02d417754/scratch-2026-12-19-83deef/analysis/swkotor2.exe"
pe=pefile.PE(EXE); BASE=pe.OPTIONAL_HEADER.ImageBase
raw=open(EXE,'rb').read()
secs=[(BASE+s.VirtualAddress,s.Misc_VirtualSize,s.PointerToRawData,s.SizeOfRawData,s.Name.rstrip(b'\0').decode()) for s in pe.sections]
def sec(name): return [s for s in secs if s[4]==name][0]
def rd(va,n):
    for v,vs,po,ps,nm in secs:
        if v<=va<v+max(vs,ps):
            o=po+va-v; return raw[o:o+n]
    return b''
def u32(va): 
    d=rd(va,4); return struct.unpack('<I',d)[0] if len(d)==4 else None
def cstr(va,maxn=100):
    d=rd(va,maxn); e=d.find(b'\0'); 
    if e<=0: return None
    t=d[:e]
    return t.decode('latin1') if all(32<=c<127 for c in t) else None
T=sec('.text'); tva=T[0]; tdata=raw[T[2]:T[2]+T[3]]
md=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_32); md.detail=False
def dis(va,n=200,stop_ret=False):
    d=rd(va,n*8); out=[]
    for i in md.disasm(d,va):
        out.append(i)
        if len(out)>=n: break
        if stop_ret and i.mnemonic=='ret': break
    return out
def show(va,n=60,stop_ret=False):
    for i in dis(va,n,stop_ret):
        note=''
        m=re.findall(r'0x[0-9a-f]{5,8}',i.op_str)
        for a in m:
            s=cstr(int(a,16),80)
            if s and len(s)>2: note+='  ; "%s"'%s
        print('%08x  %-6s %s%s'%(i.address,i.mnemonic,i.op_str,note))
def find_str(s,wide=False):
    b=s.encode('latin1') if not wide else s.encode('utf-16le')
    r=[];p=0
    while True:
        p=raw.find(b,p)
        if p<0:break
        for v,vs,po,ps,nm in secs:
            if po<=p<po+ps: r.append(v+p-po)
        p+=1
    return r
def xrefs_imm(val):
    """find 4-byte imm/disp occurrences of val in .text"""
    b=struct.pack('<I',val); r=[];p=0
    while True:
        p=tdata.find(b,p)
        if p<0:break
        r.append(tva+p);p+=1
    return r
def func_start(va):
    # walk back to likely prologue (push ebp; mov ebp,esp or after int3/ret padding)
    d=rd(va-0x1000 if va>tva+0x1000 else tva,0x1000+0) 
    return None
def aob_count(pat):
    toks=pat.split(); rx=b''.join(b'.' if t=='??' else re.escape(bytes([int(t,16)])) for t in toks)
    return [tva+m.start() for m in re.finditer(rx,tdata,re.S)]
