"""usage: dis.py <va_hex> [count] [back_bytes]  - disassemble from VA"""
import sys, pefile, capstone
P=r"C:/Users/there/AppData/Local/Claude-Data/claude_pzs8sxrjxfjjc/scratch-workspaces/43efe08a-276e-41bd-b510-a592a5793cb5/0ccc0014-8b87-4cc8-ab5c-6fb02d417754/scratch-2026-12-19-83deef/analysis/swkotor2.exe"
pe=pefile.PE(P); base=pe.OPTIONAL_HEADER.ImageBase
va=int(sys.argv[1],16); n=int(sys.argv[2]) if len(sys.argv)>2 else 40
back=int(sys.argv[3]) if len(sys.argv)>3 else 0
start=va-back
data=pe.get_data(start-base, n*8+back)
md=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_32)
for i,x in enumerate(md.disasm(data,start)):
    if i>=n+back: break
    print("%08x  %-24s %s %s"%(x.address,x.bytes.hex(),x.mnemonic,x.op_str))
