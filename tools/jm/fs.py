import sys
from jmlib import *
# find function start by walking back to padding (cc) or ret followed by push ebp/mov ebp
def fstart(va):
    off=va-tva
    p=off
    while p>0:
        if tdata[p-1]==0xcc and tdata[p:p+3]==b'\x55\x8b\xec': return tva+p
        p-=1
    return None
if __name__=='__main__':
    for a in sys.argv[1:]: print(hex(int(a,16)),'->',hex(fstart(int(a,16))))
