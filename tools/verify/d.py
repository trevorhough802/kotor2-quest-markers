import pefile,sys
from capstone import *
pe=pefile.PE('analysis/swkotor2.exe'); 
def rd(va,n):
    return pe.get_data(va-0x400000,n)
md=Cs(CS_ARCH_X86,CS_MODE_32)
for a in sys.argv[1:]:
    va,n=a.split(':'); va=int(va,16); n=int(n)
    print('==',hex(va))
    for i in md.disasm(rd(va,n),va): print(hex(i.address),i.mnemonic,i.op_str)
