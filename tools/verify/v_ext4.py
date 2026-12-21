import struct,sys,json
sys.argv=['x']
exec(open('tools/verify/v_ext2.py').read().split("r0=rim")[0])
def erf(path):
    b=open(path,'rb').read()
    n,_,ko,ro=struct.unpack_from('<IIII',b,16)[0],0,*struct.unpack_from('<II',b,24)
    out={}
    for i in range(n):
        name,rid,typ=struct.unpack_from('<16sIH',b,ko+i*24)
        o,s=struct.unpack_from('<II',b,ro+i*8)
        out[(name.split(b'\0')[0].decode().lower(),typ)]=b[o:o+s]
    return out
e=erf(G+'/Modules/204tel_dlg.erf')
dl=gff(e[('204habat',2029)])
for i,n in enumerate(dl['EntryList']):
    if n.get('Quest','').lower()=='czerkamain' and n.get('QuestEntry')==50:
        print('entry',i,{k:v for k,v in n.items() if k!='_t' and v not in (None,'',0) and k not in('AnimList',)} ) 
        for j,s in enumerate(dl['StartingList']): pass
        # find parent replies linking to entry i
        for ri,r in enumerate(dl['ReplyList']):
            for l in r.get('EntriesList',[]):
                if l.get('Index')==i: print(' reply',ri,'link',l)
        for l in dl['StartingList']:
            if l.get('Index')==i: print(' start',l)
print('---')
for ei,n in enumerate(dl['EntryList']):
    for l in n.get('RepliesList',[]):
        if l['Index']==15: print('entry',ei,'->reply15',l['Active'],l['Param1'],l['ParamStrA'],l['Not'])
for l in dl['StartingList']: print('start',l['Index'],l['Active'],l['Param1'],l['ParamStrA'])
