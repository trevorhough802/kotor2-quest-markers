import json,struct,os,sys,random
G='C:/program files (x86)/steam/steamapps/common/Knights of the Old Republic II'
d=json.load(open('data/quests.json'));ms=d['modules']
# minimal independent RIM/ERF + GFF reader
def rim(path):
    b=open(path,'rb').read()
    cnt,off=struct.unpack_from('<II',b,12)
    out={}
    for i in range(cnt):
        name,typ,rid,o,s=struct.unpack_from('<16sIIII',b,off+i*32)
        out[(name.split(b'\0')[0].decode().lower(),typ)]=b[o:o+s]
    return out
def gff(b):
    st,so,lc,lo,fc,fo,flo,fio,ldo,ldc=struct.unpack_from('<IIIIIIIII',b,8)[:0] or (0,)*10
    hdr=struct.unpack_from('<12I',b,8)
    so,sc,fo,fc,lo,lc,fdo,fdc,fio,fic,ldo,ldc=hdr
    def label(i): return b[lo+i*16:lo+i*16+16].split(b'\0')[0].decode()
    def struct_(i):
        t,do,fc_=struct.unpack_from('<III',b,so+i*12)
        if fc_==1: return {'_t':t, **field(do)}
        idx=struct.unpack_from('<%dI'%fc_,b,fio+do)
        r={'_t':t}
        for x in idx: r.update(field(x))
        return r
    def field(i):
        t,l,d_=struct.unpack_from('<III',b,fo+i*12)
        n=label(l)
        if t==0: v=d_&255
        elif t==1: v=d_&255
        elif t==2: v=d_&0xffff
        elif t==3: v=struct.unpack('<h',struct.pack('<H',d_&0xffff))[0]
        elif t==4: v=d_
        elif t==5: v=struct.unpack('<i',struct.pack('<I',d_))[0]
        elif t==8: v=struct.unpack('<f',struct.pack('<I',d_))[0]
        elif t==6: v=struct.unpack_from('<Q',b,fdo+d_)[0]
        elif t==9: v=struct.unpack_from('<d',b,fdo+d_)[0]
        elif t==10:
            o=fdo+d_; l_=struct.unpack_from('<I',b,o)[0]; v=b[o+4:o+4+l_].decode('latin1')
        elif t==11:
            o=fdo+d_; l_=b[o]; v=b[o+1:o+1+l_].decode('latin1')
        elif t==12: v='LOCSTR'
        elif t==13: v=None
        elif t==14: v=struct_(d_)
        elif t==15:
            o=ldo+d_; c=struct.unpack_from('<I',b,o)[0]
            v=[struct_(x) for x in struct.unpack_from('<%dI'%c,b,o+4)]
        elif t==7: v=None
        else: v=None
        if t==13:
            o=fdo+d_; l_=struct.unpack_from('<I',b,o)[0]; v=b[o+4:o+4+l_]
        return {n:v}
    if False: pass
    return struct_(0)
# patch: t==10 handled inline; fix by re-defining quickly
r0=rim(G+"/Modules/203tel.rim");print(list(r0)[:8])
for m in ['203tel','204tel','209tel','201tel','101per','207tel','151har','001ebo']:
    r=rim(f'{G}/Modules/{m}.rim')
    ifo=gff(r[('module',2014)]);area=ifo['Mod_Entry_Area']
    are=gff(r[(area.lower(),2012)]);mp=are['Map']
    j=ms[m]['map']
    ok=all(abs(mp[k]-j[k])<1e-4 for k in ('MapPt1X','MapPt1Y','MapPt2X','MapPt2Y','WorldPt1X','WorldPt1Y','WorldPt2X','WorldPt2Y')) and mp['MapZoom']==j['MapZoom'] and mp['MapResX']==j['MapResX'] and area==j['area_resref']
    print(m,area,ok,mp['MapPt1X'],mp['WorldPt1X'])
print('---areas')
for m in ['205tel','154har','004ebo','404dxn','603dan','907mal','007ebo','211tel']:
    r=rim(f'{G}/Modules/{m}.rim'); area=gff(r[('module',2014)])['Mod_Entry_Area']
    j=ms[m]['map']; are=gff(r[(area.lower(),2012)]); mp=are.get('Map')
    print(m,area,j['area_resref'],j['calibration_valid'],{k:mp.get(k) for k in ('MapPt1X','MapPt2X','WorldPt1X','WorldPt2X')} if mp else None)
# tags
print('---tags')
TY={'utc':2027,'utd':2042,'utp':2044,'utw':2058,'utt':2032}
import collections
miss=collections.Counter();chk=0;examples=[]
for m,v in ms.items():
    if not v['markers']: continue
    s=rim(f'{G}/Modules/{m}_s.rim'); 
    tags={}
    for (n,t),b in s.items():
        if t in TY.values():
            g=gff(b); tags.setdefault(g.get('Tag','').lower(),[]).append((n,t))
    for mk in v['markers']:
        tg=mk['target']['tag'].lower();chk+=1
        if tg not in tags:
            miss[m]+=1
            if len(examples)<8: examples.append((m,mk['id'],mk['target']['kind'],tg))
print(chk,dict(miss),examples)
