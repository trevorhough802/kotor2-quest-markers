import json,collections,sys
d=json.load(open('data/quests.json'))
print(d.keys(), d['schema'], len(d['modules']))
ms=d['modules']
tot=0;flag=0;types=collections.Counter();kinds=collections.Counter()
bad=[]
for m,v in ms.items():
    for k in v: pass
    for mk in v['markers']:
        tot+=1
        if mk['review']: flag+=1
        types[mk['type']]+=1; kinds[mk['target']['kind']]+=1
        for f in ('id','quest','type','target','conditions','label','review','notes','source'):
            if f not in mk: bad.append((m,mk.get('id'),f))
print(tot,flag,tot-flag,types,kinds,bad[:5],len(bad))
ids=[mk['id'] for v in ms.values() for mk in v['markers']]
print('dupids',len(ids)-len(set(ids)))
print(sum(1 for v in ms.values() if v['markers']), sum(1 for v in ms.values() if v['map'].get('calibration_valid')))
print([k for k,v in ms.items() if not v['map'].get('calibration_valid')])
print(list(ms['203tel'].keys()))
soft=sum(1 for v in ms.values() for mk in v['markers'] if not mk['review'] and mk['notes'])
print('soft',soft)
for m in ('203tel',):
    for mk in ms[m]['markers'][:40]:
        print(mk['id'],mk['quest'],mk['type'],mk['target']['kind'],mk['target']['tag'],mk['target'].get('pos'),mk['conditions'],mk['review'],mk['notes'])
