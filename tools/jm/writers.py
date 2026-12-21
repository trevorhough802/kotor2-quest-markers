import sys
from jmlib import *
from fs import fstart
targets=[int(a,16) for a in sys.argv[1:]]
pat=[('0x%x'%t) for t in targets]
cands=set()
for t in targets:
    for x in xrefs_imm(t): cands.add(x)
# disassemble windows around each candidate xref
seen=set()
for x in sorted(cands):
    for i in md.disasm(rd(x-8,40),x-8):
        if i.address in seen: continue
        if i.address<=x<i.address+i.size or True:
            if any(p in i.op_str for p in pat) and i.mnemonic in('mov','add','sub','inc','dec','and','or','xor','fstp','fist','fistp') and i.op_str.startswith('dword ptr [0x'):
                seen.add(i.address); print(hex(i.address),i.mnemonic,i.op_str,hex(fstart(i.address) or 0))
