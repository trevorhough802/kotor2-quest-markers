import json
from jmlib import *
from mkaob import mk
from best import best
T=[('CClientExoApp-ish journal-list accessor (reads g_pAppManager)',0x580300,'full'),
('CServerExoApp::GetGlobalVarTable (+4 then +0x100fc)',0x51c890,'full'),
('CServerExoApp::GetPartyTable/journal host (+4 then +0x1f0b4)',0x51c8d0,'full'),
('CSWGlobalVariableTable::GetBoolean',0x654740,'best'),
('CSWGlobalVariableTable::GetNumber',0x654860,'best'),
('CSWGlobalVariableTable::FindIndex(name)',0x6545b0,'full'),
('CSWGlobalVariableTable::GetLocation',0x654970,'best'),
('journal list lazy getter (this+0x1b0)',0x5f7ae0,'best'),
('CSWJournal list::GetEntryState(plotId)',0x6d0d40,'best'),
('VM ExecuteCommand GetJournalEntry',0x681350,'best'),
('VM ExecuteCommand GetGlobalBoolean(0x242)/GetGlobalNumber(0x244)',0x67db70,'best'),
('VM ExecuteCommand AddJournalQuestEntry',0x66c160,'best'),
('CGuiInGame::ShowInGameMenu(idx)',0x7c9df0,'best'),
('CGuiInGame::HideInGameMenu',0x7ca060,'full'),
('CGuiInGame::SwitchMenu(old,new) lazy panel creation',0x7d0760,'best'),
('CClientExoAppInternal->GuiInGame trampoline (+0x40)',0x78c330,'full'),
('CClientExoApp::GetGuiScene ([[this+4]+0x274])',0x73fea0,'full'),
('CSWGuiMainInterface ctor',0x747210,'best'),
('CSWGuiMainInterface::UpdateMinimap',0x750790,'full'),
('CSWGuiMainInterface::SetMinimapTexture(lbl_map<resref>)',0x750c10,'best'),
('CSWSArea::UpdateMapPartyPositions',0x53a8b0,'best'),
('CSWAreaMap::WorldToMapPx',0x5f7060,'best'),
('CSWAreaMap::SetData (ARE Map calibration)',0x5f6b90,'best'),
('CSWAreaMap::GetPartyPx(idx,&x,&y)',0x5f7350,'best'),
('CSWAreaMap::GetHeadingAngle(facing)',0x5f7170,'best'),
('CSWAreaMap::GetSize(&resX,&resY,&words)',0x5f7010,'best'),
('server area getter (cached at +0x1f328)',0x52f4c0,'best'),
('CServerExoApp::GetCurrentArea',0x51bd90,'best'),
('GUI PushScissor (-> glScissor)',0x479460,'best'),
]
out=[]
for name,va,mode in T:
    if mode=='full':
        p=mk(va,40); r=aob_count(p); off=0
        # trim trailing cc
        if len(r)!=1:
            b=best(va)
            if b: p,s,r=b; off=s-va
            else: p=None
    else:
        b=best(va)
        if b: p,s,r=b; off=s-va
        else: p=None;r=[]
    if p:
        mt=r[0]
        out.append(dict(name=name,addr=hex(va),aob=p,aob_offset_to_func=hex(off),count=len(aob_count(p)),match=hex(mt)))
    else: out.append(dict(name=name,addr=hex(va),aob=None))
json.dump(out,open('final.json','w'),indent=1)
for o in out: print(o['addr'],o.get('count'),o.get('aob_offset_to_func'),o['name']); print('   ',o.get('aob'))
