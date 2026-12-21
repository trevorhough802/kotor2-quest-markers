from jmlib import *
import re as _re
# type descriptors: vtable ptr, spare, ".?AV..."
out=[]
for m in _re.finditer(rb'\.\?A[VU][A-Za-z0-9_@?$]+@@\x00',raw):
    p=m.start()
    for v,vs,po,ps,nm in secs:
        if po<=p<po+ps: out.append((v+p-po-8,m.group()[:-1].decode()))
import sys
kw=sys.argv[1:]
for a,n in out:
    if not kw or any(k.lower() in n.lower() for k in kw): print(hex(a),n)
print(len(out))
