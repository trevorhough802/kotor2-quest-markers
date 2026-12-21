# list all vtables (via COLs from RTTI) : find COLs referencing type descriptors, then vtables pointing to COLs
from jmlib import *
import re as _re
def build():
    tds={}
    for m in _re.finditer(rb'\.\?A[VU][A-Za-z0-9_@?$]+@@\x00',raw):
        p=m.start()
        for v,vs,po,ps,nm in secs:
            if po<=p<po+ps: tds[v+p-po-8]=m.group()[:-1].decode()
    # COLs: signature 0, offset, cdoffset, typedesc
    cols={}
    rd_=sec('.rdata'); 
    for td,n in tds.items():
        b=struct.pack('<I',td)
        for v,vs,po,ps,nm in secs:
            if nm not in('.rdata','.data'):continue
            blob=raw[po:po+ps];q=0
            while True:
                q=blob.find(b,q)
                if q<0:break
                a=v+q-12
                if q>=12 and struct.unpack('<I',blob[q-12:q-8])[0]==0:
                    cols[a]=(n,struct.unpack('<I',blob[q-8:q-4])[0])
                q+=4
    vt={}
    for c,(n,off) in cols.items():
        b=struct.pack('<I',c)
        for v,vs,po,ps,nm in secs:
            if nm not in('.rdata',):continue
            blob=raw[po:po+ps];q=0
            while True:
                q=blob.find(b,q)
                if q<0:break
                vt.setdefault(n,[]).append((v+q+4,off));q+=4
    return vt
if __name__=='__main__':
    import pickle
    vt=build(); pickle.dump(vt,open('vt.pkl','wb'))
    for k in sys.argv[1:] if False else []: pass
    import sys
    for n,l in vt.items():
        if any(s.lower() in n.lower() for s in sys.argv[1:]): print(n,[(hex(a),o) for a,o in l])
