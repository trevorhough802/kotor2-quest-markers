import json,collections
from pykotor.extract.installation import Installation
from pykotor.resource.formats.gff import read_gff
G='C:/program files (x86)/steam/steamapps/common/Knights of the Old Republic II'
inst=Installation(G)
from pykotor.resource.type import ResourceType
r=inst.resource('global',ResourceType.JRL)
g=read_gff(r.data)
cats=g.root.get_list('Categories')
q={}
for c in cats:
    q[c.get_string('Tag').lower()]={e.get_uint32('ID'):e.get_uint8('End') for e in c.get_list('EntryList')}
print(len(q))
d=json.load(open('data/quests.json'))['modules']
used=collections.Counter();bad=[];badend=[];nst=0
for m,v in d.items():
    for mk in v['markers']:
        p=mk['quest'].lower()
        if p not in q: bad.append((mk['id']));continue
        used[p]+=1
        if mk['stage'] not in q[p]: badend.append(mk['id'])
        for c in mk['conditions']:
            if 'journal' in c and c['journal']['plot'].lower() not in q: bad.append(mk['id'])
print('quests with markers',len(used),'bad plot',bad[:5],len(bad),'bad stage',badend[:5],len(badend))
# czerkamain 50 end flag
print(q['czerkamain'].get(50), q['high_stakes'].get(30))
print('czerkamain',q['czerkamain'])
import collections
print(collections.Counter(type(mk['stage']).__name__+(':?' if mk['stage']=='?' else '') for v in d.values() for mk in v['markers']))
nq=[(i) for i in badend if ':?:' not in i]
print(len(nq),nq)
for mk in d['204tel']['markers']:
    if mk['quest']=='czerkamain': print(mk['id'],mk['type'],mk['stage'],mk['conditions'],mk['review'],mk['notes'],mk['source'])
for mk in d['204tel']['markers']:
    if mk['id'].startswith('204tel:high'): print(mk['id'])
print('----')
c=[c for c in cats if c.get_string('Tag').lower()=='czerkamain'][0]
for e in c.get_list('EntryList'): print(e.get_uint32('ID'), [(l,t) for l,t,_ in [(l,t,0) for t,l,_v in e]] if False else '', e.get_uint16('End'), e.get_uint8('End'))
print([m for m,v in d.items() for mk in v['markers'] if mk['stage'] is None and not mk['review']][:5])
for i in badend:
    for v in d.values():
        for mk in v['markers']:
            if mk['id']==i and mk['stage'] is not None: print(i,mk['review'],mk['notes'])
print('=====')
by=collections.defaultdict(list)
for v in d.values():
    for mk in v['markers']: by[mk['quest'].lower()].append(mk)
un=[k for k,l in by.items() if any(not m['review'] for m in l)]
hc=[k for k,l in by.items() if any(not m['review'] and not m['notes'] for m in l)]
fo=[k for k,l in by.items() if all(m['review'] for m in l)]
print(len(by),len(un),len(hc),fo, sorted(set(q)-set(by)))
