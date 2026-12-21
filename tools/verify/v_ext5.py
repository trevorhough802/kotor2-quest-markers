import sys,json
exec(open('tools/verify/v_ext2.py').read().split("r0=rim")[0])
d=json.load(open('data/quests.json'))['modules']
for m,tags in [('203tel',['harra','203_chano','computerpanel','203_batono']),('209tel',None),('204tel',['204_habat'])]:
    r=rim(f'{G}/Modules/{m}.rim'); s=rim(f'{G}/Modules/{m}_s.rim')
    git=gff(r[(m,2023)])
    tpl={}
    for (n,t),b in s.items():
        if t in (2027,2042,2044,2058,2032): tpl[n]=gff(b).get('Tag','')
    lists=[('Creature List',2027),('Door List',2042),('Placeable List',2044),('List',2032),('WaypointList',2058)]
    found={}
    for ln in ('Creature List','Door List','Placeable List','TriggerList','WaypointList'):
        for ins in git.get(ln,[]):
            rr=ins.get('TemplateResRef','').lower()
            tg=tpl.get(rr)
            if tg is None: continue
            x=ins.get('XPosition',ins.get('X')); y=ins.get('YPosition',ins.get('Y')); z=ins.get('ZPosition',ins.get('Z'))
            found.setdefault(tg.lower(),[]).append((ln,rr,round(x,3),round(y,3),round(z,3)))
    cnt=0;bad=0
    for mk in d[m]['markers']:
        t=mk['target']['tag'].lower()
        if t in found:
            cnt+=1
            f=found[t][0]
            if [f[2],f[3],f[4]]!=[round(x,3) for x in mk['target']['pos']] or len(found[t])!=mk['target']['instances']:
                bad+=1; print('MISMATCH',mk['id'],f,found[t][:2],mk['target']['pos'],mk['target']['instances'])
    print(m,'checked',cnt,'bad',bad,'of',len(d[m]['markers']))
