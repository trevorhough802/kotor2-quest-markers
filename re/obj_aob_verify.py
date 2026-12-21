import sys
sys.path.insert(0,'C:/Users/there/AppData/Local/Claude-Data/claude_pzs8sxrjxfjjc/scratch-workspaces/43efe08a-276e-41bd-b510-a592a5793cb5/0ccc0014-8b87-4cc8-ab5c-6fb02d417754/scratch-2026-12-19-83deef/re')
import re
from relib import TB,TD,u32
import obj_aob
targets=[('CServerExoApp::GetObjectArray (internal+0x1005c)',0x51c080),
('CServerExoApp::GetPartyTable (internal+0x1f0b4)',0x51c8d0),
('CServerExoApp::GetPlayerList (internal+0x10064)',0x51c2a0),
('CGameObjectArray::GetGameObject(id,&out)',0x53dfb0),
('CServerExoAppInternal::GetModule (cache +0x1f324/+0x1f328, id +0x10060)',0x52f4c0),
('CServerExoAppInternal::GetAreaByGameObjectID (cache +0x1f32c/+0x1f330)',0x537be0),
('CSWSArea::AddObjectToArea (list +0x194)',0x522bf0),
('CSWSArea::FindInsertIndexByX (binary search; reads g_pAppManager)',0x522af0),
('CGameObject ctor (id +4, type +8)',0x53d660),
('CSWSObject ctor',0x53e830),
('CSWSCreature::SetAppearanceDimensions (+0x1184,+0x380)',0x57fce0),
('CSWSObject::GetCurrentHitPoints vslot 0x9c (+0xe0)',0x5413c0),
('CSWSCreatureStats::GetTagPtr (stats+0x24 -> creature+0x18)',0x6b6b30),
('CSWPartyTable::IsMember(id)',0x5fafd0),
('CSWPartyTable::GetNPCSlotIndex(id)',0x5fdbf0),
('CAppManager ctor (g_pAppManager creator)',0x401730)]
for name,va in targets:
    s,h=obj_aob.gen(va,10,90)
    parts=s.split()
    rx=b''.join((re.escape(bytes([int(p,16)])) if p!='??' else b'.') for p in parts)
    allh=[TB+m.start() for m in re.finditer(b'(?=('+rx+b'))',TD,re.S)]
    print('%s\n  VA 0x%08X  matches=%d %s\n  AOB: %s'%(name,va,len(allh),[hex(x) for x in allh],s))
# capture check
s,h=obj_aob.gen(0x522af0,10,90)
print('g_pAppManager imm at match+10:',hex(u32(0x522af0+10)))
