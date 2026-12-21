import pefile,re,sys
from capstone import *
pe=pefile.PE('analysis/swkotor2.exe')
data=open('analysis/swkotor2.exe','rb').read()
t=[s for s in pe.sections if s.Name.startswith(b'.text')][0]
tb=t.get_data(); base=0x400000+t.VirtualAddress
def scan(sig):
    parts=sig.split(); pat=b''.join(b'.' if p=='??' else re.escape(bytes([int(p,16)])) for p in parts)
    r=re.compile(pat,re.S)
    return [base+m.start() for m in r.finditer(tb,0)] if False else [base+i for i in ov(r)]
def ov(r):
    out=[];p=0
    while True:
        m=r.search(tb,p)
        if not m:break
        out.append(m.start());p=m.start()+1
    return out
S={
'appmgr':'55 8B EC 83 EC 24 89 4D DC A1 ?? ?? ?? ?? 8B 48 08 89 4D E4',
'objarr':'55 8B EC 83 EC 08 89 4D F8 8B 45 F8 8B 48 04 8B 91 5C 00 01 00',
'getobj':'55 8B EC 83 EC 18 89 4D E8 8B 45 08 25 FF FF FF 7F',
'getmod':'55 8B EC 83 EC 0C 89 4D F4 8B 45 F4 8B 4D F4',
'area':'55 8B EC 6A FF 68 ?? ?? ?? ?? 64 A1 00 00 00 00 50 83 EC 40 A1 ?? ?? ?? ?? 33 C5 50 8D 45 F4 64 A3 00 00 00 00 89 4D B8 A1 ?? ?? ?? ?? 8B 48 08 89 4D CC',
'cgo':'55 8B EC 51 89 4D FC 8B 45 FC C7 00 ?? ?? ?? ?? 8B 4D FC 8B 55 0C',
'cswsobj':'55 8B EC 6A FF 68 ?? ?? ?? ?? 64 A1 00 00 00 00 50 83 EC 50 A1 ?? ?? ?? ?? 33 C5 50 8D 45 F4 64 A3 00 00 00 00 89 4D A4 8B 45 0C',
'creat':'55 8B EC 83 EC 78 89 4D 88 D9 05 ?? ?? ?? ??',
'plist':'55 8B EC 83 EC 08 89 4D F8 8B 45 F8 8B 48 04 8B 91 64 00 01 00',
'ptable':'55 8B EC 51 89 4D FC 8B 45 FC 8B 40 04 05 B4 F0 01 00',
'arealook':'55 8B EC 83 EC 0C 89 4D F4 8B 45 F4 8B 88 2C F3 01 00',
}
for k,v in S.items(): print(k,[hex(x) for x in scan(v)])
def dis(va,n=40):
    off=va-0x400000-t.VirtualAddress
    for i in Cs(CS_ARCH_X86,CS_MODE_32).disasm(tb[off:off+n*6],va):
        print(hex(i.address),i.mnemonic,i.op_str)
        n-=1
        if n<=0:break
import sys
for a in sys.argv[1:]:
    print("--",a);dis(int(a,16),400)
