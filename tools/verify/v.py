import json,re,pefile,sys
from capstone import *
P='analysis/swkotor2.exe'
pe=pefile.PE(P); data=open(P,'rb').read()
t=[s for s in pe.sections if s.Name.startswith(b'.text')][0]
tb=data[t.PointerToRawData:t.PointerToRawData+t.SizeOfRawData]; tva=0x400000+t.VirtualAddress
def scan(a):
    toks=a.split(); pat=b''.join((b'.' if x=='??' else re.escape(bytes([int(x,16)]))) for x in toks)
    return [tva+m.start() for m in re.finditer(b'(?s)'+pat,tb)]
for e in json.load(open('tools/jm/final.json')):
    m=scan(e['aob']); print(e['name'][:50],e['addr'],e.get('aob_offset_to_func'),len(m),[hex(x) for x in m[:3]])
