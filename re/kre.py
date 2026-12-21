"""Static RE helper library + CLI (read-only).
CLI:
  kre.py xref <va>            list instructions referencing absolute address <va> (operand disp/imm), with function start
  kre.py calls <va>           list call sites to function <va>
  kre.py fn <va> [n]          disassemble function containing/starting at <va> (n insns, default 120)
  kre.py str <text>           find ASCII strings containing text, with xrefs
  kre.py strw <text>          same for UTF-16
"""
import sys, os, pickle, struct, re, pefile, capstone
P=r"C:/Users/there/AppData/Local/Claude-Data/claude_pzs8sxrjxfjjc/scratch-workspaces/43efe08a-276e-41bd-b510-a592a5793cb5/0ccc0014-8b87-4cc8-ab5c-6fb02d417754/scratch-2026-12-19-83deef/analysis/swkotor2.exe"
pe=pefile.PE(P); base=pe.OPTIONAL_HEADER.ImageBase
text=[s for s in pe.sections if s.Name.startswith(b".text")][0]
tdata=text.get_data(); tb=base+text.VirtualAddress
md=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_32); md.detail=True
CACHE=os.path.join(os.environ.get("TEMP","."),"kotor2_ins.pkl")
def load():
    if os.path.exists(CACHE):
        return pickle.load(open(CACHE,"rb"))
    out=[]; off=0
    while off<len(tdata):
        got=False
        for i in md.disasm(tdata[off:],tb+off):
            out.append((i.address,i.size,i.mnemonic,i.op_str,bytes(i.bytes)))
            off=i.address+i.size-tb; got=True
        if off>=len(tdata): break
        if not got or True:
            # undecodable byte; skip
            if not got or off<len(tdata) and False: off+=1
            else:
                # md.disasm stopped on bad byte
                off+=1
    pickle.dump(out,open(CACHE,"wb")); return out
INS=load(); IDX={a:k for k,(a,*_) in enumerate(INS)}
def secdata(va):
    for s in pe.sections:
        lo=base+s.VirtualAddress
        if lo<=va<lo+max(s.Misc_VirtualSize,s.SizeOfRawData): return s,va-lo
def cstr(va,maxl=60):
    r=secdata(va)
    if not r: return None
    d=r[0].get_data(); o=r[1]; e=d.find(b"\0",o)
    if 0<e-o<maxl and all(32<=c<127 for c in d[o:e]): return d[o:e].decode()
def func_start(va):
    k=IDX.get(va)
    if k is None:
        import bisect
        ks=[a for a,*_ in INS]; k=max(0,bisect.bisect_right(ks,va)-1)
    while k>0:
        a,sz,m,o,b=INS[k]
        if b[:3]==b"\x55\x8b\xec" or (m=="push" and o=="ebp" and INS[k+1][3]=="ebp, esp"):
            # require previous is ret/int3/nop padding
            pm=INS[k-1][2]
            if pm in("ret","int3","nop","jmp") or INS[k-1][4][:1]==b"\xcc": return a
        k-=1
    return INS[0][0]
def show(a,sz,m,o,b):
    note=""
    for mm in re.finditer(r"0x[0-9a-f]{5,8}",o):
        v=int(mm.group(),16); s=cstr(v)
        if s: note=' ; "%s"'%s
    return "%08x  %-20s %s %s%s"%(a,b.hex(),m,o,note)
def cmd_xref(va):
    pat=re.compile(r"\b0x%x\b"%va)
    for a,sz,m,o,b in INS:
        if pat.search(o): print(show(a,sz,m,o,b),"   [fn %08x]"%func_start(a))
def cmd_calls(va):
    for a,sz,m,o,b in INS:
        if m=="call" and o=="0x%x"%va: print("%08x  [fn %08x]"%(a,func_start(a)))
def cmd_fn(va,n=120):
    s=func_start(va) if len(sys.argv)<5 else va
    k=IDX[s]
    for i in range(k,min(k+n,len(INS))): print(show(*INS[i]))
def cmd_str(t,wide=False):
    for s in pe.sections:
        d=s.get_data(); pat=t.encode("utf-16-le") if wide else t.encode()
        for m in re.finditer(re.escape(pat),d):
            va=base+s.VirtualAddress+m.start()
            # extend to start of string
            st=m.start()
            while st>0 and d[st-1:st]!=b"\0" and (not wide or True) and m.start()-st<64: st-=1
            print("STR %s @%08x: %s"%(s.Name.decode().strip("\0"),va,d[st:st+80].split(b"\0")[0]))
            pat2=re.compile(r"\b0x%x\b"%va)
            for a,sz,mm,o,b in INS:
                if pat2.search(o): print("    xref",show(a,sz,mm,o,b),"[fn %08x]"%func_start(a))
if __name__=="__main__":
    c=sys.argv[1]
    if c=="xref": cmd_xref(int(sys.argv[2],16))
    elif c=="calls": cmd_calls(int(sys.argv[2],16))
    elif c=="fn": cmd_fn(int(sys.argv[2],16),int(sys.argv[3]) if len(sys.argv)>3 else 120)
    elif c=="str": cmd_str(sys.argv[2])
    elif c=="strw": cmd_str(sys.argv[2],True)
