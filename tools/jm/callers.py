import sys
from jmlib import *
from fs import fstart
# find E8 rel32 calls to target
def callers(t):
    r=[];p=0
    while True:
        p=tdata.find(b'\xe8',p)
        if p<0:break
        rel=struct.unpack('<i',tdata[p+1:p+5])[0] if p+5<=len(tdata) else 0
        if tva+p+5+rel==t: r.append(tva+p)
        p+=1
    return r
if __name__=='__main__':
    for a in sys.argv[1:]:
        t=int(a,16); c=callers(t); print(hex(t),[(hex(x),hex(fstart(x))) for x in c])
