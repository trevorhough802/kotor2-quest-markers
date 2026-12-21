import sys
from jmlib import *
def mk(va,maxbytes=48,skip=0):
    d=rd(va,maxbytes+16); out=[]; used=0; first=True
    for i in md.disasm(d,va):
        if used+i.size>maxbytes: break
        b=list(i.bytes); w=[False]*i.size
        if i.mnemonic=='call' and i.size==5 and b[0]==0xE8:
            for k in range(1,5): w[k]=True
        elif i.mnemonic=='jmp' and b[0]==0xE9:
            for k in range(1,5): w[k]=True
        elif i.size>=5 and b[0]==0x0F and 0x80<=b[1]<=0x8F:
            for k in range(2,6): w[k]=True
        for k in range(1,i.size-3):
            v=struct.unpack('<I',bytes(b[k:k+4]))[0]
            if 0x400000<=v<0xB00000 and not (i.mnemonic in('push',) and False):
                for j in range(4): w[k+j]=True
        out+=['??' if w[k] else '%02X'%b[k] for k in range(i.size)]
        used+=i.size
    return ' '.join(out)
if __name__=='__main__':
    va=int(sys.argv[1],16); n=int(sys.argv[2]) if len(sys.argv)>2 else 48
    p=mk(va,n); r=aob_count(p); print(p); print('count',len(r),[hex(x) for x in r])
