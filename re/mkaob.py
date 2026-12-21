"""Generate a unique AOB for code at VA.  usage: mkaob.py <va_hex> [min_insns=6] [--loose] [--back N]
Wildcards rel32 call/jmp targets and absolute image addresses (relocation-dependent); --loose also wildcards
[ebp+disp] stack offsets. Extends the window instruction by instruction until exactly one .text match."""
import sys; sys.path.insert(0,"re")
import kre, aob_scan, capstone
from capstone.x86 import X86_OP_MEM, X86_OP_IMM
def build(va,n,loose):
    k=kre.IDX[va]; toks=[]; first=va
    md=kre.md
    for i in range(k,k+n):
        a,sz,m,o,b=kre.INS[i]
        ins=next(md.disasm(b,a))
        mask=[False]*sz
        enc=ins.encoding if hasattr(ins,"encoding") else None
        disp_off=ins.disp_offset; disp_sz=ins.disp_size; imm_off=ins.imm_offset; imm_sz=ins.imm_size
        if m in("call","jmp") or m.startswith("j"):
            if sz in (5,6) and b[0] in (0xe8,0xe9,0x0f):
                for j in range(sz-4,sz): mask[j]=True
        for op in ins.operands:
            if op.type==X86_OP_MEM and disp_sz==4:
                if op.mem.base==0 and op.mem.index==0:   # absolute
                    for j in range(disp_off,disp_off+4): mask[j]=True
                elif loose and op.mem.base in (capstone.x86.X86_REG_EBP,):
                    for j in range(disp_off,disp_off+4): mask[j]=True
            if op.type==X86_OP_MEM and disp_sz==1 and loose and op.mem.base==capstone.x86.X86_REG_EBP:
                mask[disp_off]=True
            if op.type==X86_OP_IMM and imm_sz==4 and 0x400000<=op.imm<0xb00000 and m in("push","mov"):
                for j in range(imm_off,imm_off+4): mask[j]=True
        toks+=["??" if mask[j] else "%02X"%b[j] for j in range(sz)]
    return " ".join(toks)
if __name__=="__main__":
    va=int(sys.argv[1],16); n=int(sys.argv[2]) if len(sys.argv)>2 and not sys.argv[2].startswith("--") else 6
    loose="--loose" in sys.argv
    back=0
    if "--back" in sys.argv: back=int(sys.argv[sys.argv.index("--back")+1])
    start=kre.INS[kre.IDX[va]-back][0]
    for nn in range(n+back,n+back+40):
        s=build(start,nn,loose); r=aob_scan.scan(s)
        if len(r)==1:
            print("AOB",s); print("match_count 1 at %x (offset-of-target %d bytes)"%(r[0],va-start)); break
    else: print("no unique AOB found; last count",len(r)); print(s)
