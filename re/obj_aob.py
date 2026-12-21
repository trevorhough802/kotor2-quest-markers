"""AOB generator/verifier for track_objects (read-only static). usage: obj_aob.py <va> [minlen] [maxlen]
Masks rel32 call/jmp targets and abs-address disp32/imm32 (0x400000..0xB00000); keeps small displacements.
"""
import sys
sys.path.insert(0,'C:/Users/there/AppData/Local/Claude-Data/claude_pzs8sxrjxfjjc/scratch-workspaces/43efe08a-276e-41bd-b510-a592a5793cb5/0ccc0014-8b87-4cc8-ab5c-6fb02d417754/scratch-2026-12-19-83deef/re')
import re, capstone
from relib import raw, TB, TD, B, rb, md as _md
md=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_32); md.detail=True
def masked(va,nbytes):
    code=rb(va,nbytes+16); out=[]; pos=0
    for i in md.disasm(code,va):
        if pos>=nbytes: break
        b=bytearray(i.bytes); m=[True]*len(b)
        enc=i.encoding if hasattr(i,'encoding') else None
        # relative branch
        if i.mnemonic in('call','jmp') or i.mnemonic.startswith('j'):
            if len(b)>=5 and b[0] in (0xe8,0xe9): 
                for k in range(1,5): m[k]=False
            elif len(b)==6 and b[0]==0x0f:
                for k in range(2,6): m[k]=False
        else:
            # disp32 / imm32 in abs range
            do=i.disp_offset; ds=i.disp_size; io=i.imm_offset; isz=i.imm_size
            if ds==4 and do:
                v=int.from_bytes(b[do:do+4],'little')
                if B<=v<0xb00000:
                    for k in range(do,do+4): m[k]=False
            if isz==4 and io:
                v=int.from_bytes(b[io:io+4],'little')
                if B<=v<0xb00000:
                    for k in range(io,io+4): m[k]=False
        out.append((b,m)); pos+=len(b)
    return out
def pattern(va,nbytes):
    parts=[]
    for b,m in masked(va,nbytes):
        for x,keep in zip(b,m): parts.append('%02X'%x if keep else '??')
    return parts
def scan(parts):
    # regex scan in .text
    rx=b''.join((re.escape(bytes([int(p,16)])) if p!='??' else b'.') for p in parts)
    return [TB+m.start() for m in re.finditer(rx,TD,re.S)]
def gen(va,minlen=12,maxlen=80):
    for n in range(minlen,maxlen+1,1):
        p=pattern(va,n)
        # ensure matches only at va
        hits=scan(p)
        if hits==[va]: return ' '.join(p),hits
    p=pattern(va,maxlen); return ' '.join(p),scan(p)
if __name__=='__main__':
    va=int(sys.argv[1],16); mn=int(sys.argv[2]) if len(sys.argv)>2 else 12; mx=int(sys.argv[3]) if len(sys.argv)>3 else 80
    s,h=gen(va,mn,mx); print(hex(va),len(h),[hex(x) for x in h][:4]); print(s)
