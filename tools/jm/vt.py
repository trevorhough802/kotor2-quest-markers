import sys
from jmlib import *
def vtname(vt):
    col=u32(vt-4)
    if not col: return None
    td=u32(col+12)
    return cstr(td+8,100) if td else None
if __name__=='__main__':
    for a in sys.argv[1:]: print(a,vtname(int(a,16)))
