# Track: app manager, module name, game-state flags (KOTOR II Aspyr Steam, swkotor2.exe x86)

Analysis binary: analysis/swkotor2.exe (SHA-256 6A522E71...FFEF, ImageBase 0x400000, .text 0x401000..0x985000,
.rdata 0x986000, .data 0x9F4000; the globals below live in the zero-initialised tail of .data/.bss).
All VAs are for this build; add/subtract ImageBase for RVAs. Everything was derived statically (pefile+capstone); the
game was NOT run. "VERIFIED" = read directly in disassembly (writer/reader/ctor seen). "INFERRED" = follows from verified
code but the runtime value/meaning was not observed.

The binary ships full MSVC RTTI (388 `.?AV` type descriptors), so every class name below is read from the binary, not guessed.
Helper scripts (all in re/): aob_scan.py (scanner), mkaob.py (auto-generates a unique AOB for a VA), kre.py (xrefs, calls, fn dump,
strings), rtti.py (class -> vtable map), ctormap.py, ctx.py, wrap.py, fnstr.py, kdis.py.

## 1. Globals

| name | VA | RVA | type | how found | status |
|---|---|---|---|---|---|
| g_pAppManager | 0x00A1B4A4 | 0x61B4A4 | CAppManager* (heap, 0x20 bytes) | single writer `mov [0xA1B4A4],eax` at 0x407A7C inside WinMain (0x407920): `eax = new CAppManager (0x20 bytes) ; ctor 0x401730`. ~1300 readers. Zeroed at shutdown (0x40868D). | VERIFIED |
| g_hWnd ("Render Window") | 0x00A1B484 | 0x61B484 | HWND | single writer `mov [0xA1B484],ecx` at 0x408C02 (fn 0x408AF0) right after CreateWindowEx (class name "Render Window", style 0x2CA0000) and a NULL check; read in WinMain at 0x40840E (feeds GetDC/SwapBuffers). Zeroed 0x4098AE on destroy. | VERIFIED |
| g_pConfig-ish | 0x00A1B488 | | (not needed) swKotor2.ini object, new 0x18 bytes at 0x4079C4 | VERIFIED but irrelevant |
| conversation byte | 0x00A309BC | 0x6309BC | u8: 1 while "arg==1" conversation mode set | written only by 0x7CEB9C (SetConversationState); read by 5 input fns (0x4421F0, 0x4426F0, 0x442C90, 0x443190, 0x445310) | VERIFIED storage, INFERRED meaning (see 4.4) |

### AOBs (each proven to match exactly ONE location in .text of the analysis exe; count from aob_scan.py)

```
g_pAppManager  writer  (value = *(u32*)(hit+7))
  8B 85 ?? ?? ?? ?? A3 ?? ?? ?? ?? 8B 4D 14 51 8B 55 08 52 E8 ?? ?? ?? ?? 83 C4 08        matches=1  @0x407A76
  minimal (exact address baked, only valid for this build):  A3 A4 B4 A1 00                matches=1  @0x407A7C
g_hWnd         writer  (value = *(u32*)(hit+28))
  83 7D ?? 00 75 11 C7 45 FC FF FF FF FF 8D 4D ?? E8 ?? ?? ?? ?? EB 18 8B 4D ?? 89 0D ?? ?? ?? ??   matches=1 @0x408BE8
  reader in WinMain (value = *(u32*)(hit+1)):  A1 ?? ?? ?? ?? 50 FF 15 ?? ?? ?? ?? 89 45 EC E8 ?? ?? ?? ??   matches=1 @0x40840E
  minimal: 89 0D 84 B4 A1 00                                                             matches=1  @0x408C02
```
(0x407A76 equals the "site" the old overlay logged, so the old overlay used the same instruction. For g_hWnd the old log site
0x408430 is the instruction after the 0x40840E reader; both refer to the same global 0xA1B484.)

Chain-offset anchors. Each AOB below embeds the field offset it proves (bytes in `[]`), so a hit both locates and confirms the layout:
```
CClientExoAppInternal+0x18 -> CSWCModule*   fn 0x726F80   55 8B EC 51 89 4D FC 8B 45 FC 8B 40 [18] 8B E5 5D          matches=1
CClientExoApp::GetInGameGui = [int+0x40]     fn 0x73F750   55 8B EC 83 EC 08 89 4D F8 8B 45 F8 8B 48 04 8B 51 [40] 89 55 FC 8B 45 FC 8B E5   matches=1
CClientExoApp::GetGuiManager = [int+0x274]   fn 0x73FEA0   55 8B EC 83 EC 08 89 4D F8 8B 45 F8 8B 48 04 8B 91 [74 02 00 00] 89 55 FC 8B 45 FC 8B E5   matches=1
debug "Module: %s" chain (appMgr+4 -> client -> module) fn 0x7AC090, site 0x7AC0FA:
   8B 15 ?? ?? ?? ?? 8B 42 04 89 45 ?? 8B 4D ?? E8 ?? ?? ?? ?? 85 C0 74 52 8B 0D ?? ?? ?? ??       matches=1 (@0x7AC0FA)
CSWCModule name store (this+0x38 = module name from server msg) fn 0x7F3040 site 0x7F31C1:
   8B 4D ?? E8 ?? ?? ?? ?? 89 85 ?? ?? ?? ?? 8B 8D ?? ?? ?? ?? 89 8D ?? ?? ?? ?? C7 45 ?? 01 00 00 00 8B 95 ?? ?? ?? ?? 52 8B 8D ?? ?? ?? ??   matches=1
CSWCModule camera (+0x40)  site 0x7F30FD: 68 ?? ?? ?? ?? E8 ?? ?? ?? ?? 83 C4 04 8B 8D 20 FF FF FF 89 41 40      matches=1
CSWCModule area   (+0x48)  site 0x7F30DB: 89 48 48 8B 95 ?? ?? ?? ?? 83 7A 48 00 75 07                           matches=1
CServerExoApp created lazily, stored at appMgr+8 : fn 0x401BC0 (CAppManager::CreateServer)
   55 8B EC 6A FF 68 ?? ?? ?? ?? 64 A1 ?? ?? ?? ?? 50 83 EC 10 A1 ?? ?? ?? ?? 33 C5 50 8D 45 F4 64 A3 ?? ?? ?? ?? 89 4D E8 8B 45 E8 83 78 08 00     matches=1
```
Robustness note: the wildcarded `[ebp+disp]` stack slots change with compiler flags; if a rebuilt exe breaks the strict AOBs use the
`--loose` variants from `mkaob.py` (wildcards all ebp displacements). The byte-exact anchors that matter are the field offsets above.

## 2. Pointer chain (all VERIFIED unless marked)

```
CAppManager (0x20 bytes, ctor 0x401730)
  +0x00  void*  (0x40000-byte scratch buffer, lazily allocated 0x401CF0)       (verified, irrelevant)
  +0x04  CClientExoApp*      vtbl 0x99D684 (RTTI CClientExoApp), 8 bytes, always created in ctor
  +0x08  CServerExoApp*      vtbl 0x992398 (RTTI CServerExoApp), 8 bytes. NULL until CreateServer(0x401BC0) runs  (=> NULL in main menu, "app=1/1/0" in old log)
  +0x0C, +0x10  0x184-byte objects (ctor 0x51B830)   (unknown role)
  +0x14  0x3C-byte object (ctor 0x4018C0)           (unknown role)
  +0x18  DWORD  GetTickCount-ish result            (ctor: call [0x9860C4])
CClientExoApp: +0x00 vtbl, +0x04 CClientExoAppInternal*  (0x4DC bytes, ctor 0x780460)
CServerExoApp: +0x00 vtbl, +0x04 CServerExoAppInternal*  (0x1F350 bytes, ctor 0x52EBE0)
```
Client wrapper methods all do `ecx=[this+4]` then forward, so `[[appMgr+4]+4]` is the internal. The old log's
`clientInt=[[appMgr+4]+4]`, `serverInt=[[appMgr+8]+4]` agree with this layout.

### CClientExoAppInternal fields (offset:type:meaning)
```
+0x14  CGameObject-derived* (0x18 bytes, ctor 0x53D690)  - recreated by Reset fn 0x785410; role unproven (old overlay also saw a name string via this; NOT confirmed)
+0x18  CSWCModule*        VERIFIED  loaded client module; allocated by 0x785380/0x788D90 (new 0x13C, ctor 0x7F2AB0); freed+zeroed in 0x785410 (0x78548E-0x7854C0). 0 = no module loaded.
+0x40  CSWGuiInGame*      VERIFIED  getter 0x73F750 (name is mine: "GuiInGame"; it's the in-game GUI controller, panels created by 0x7BE4C0)
+0x274 CSWGuiManager*     VERIFIED  getter 0x73FEA0 (name is mine). 0xA8-byte object, ctor 0x4100C0, created at 0x78A1ED.
+0x278 CSWGuiLoadScreen*  VERIFIED  created 0x7819E0 (ctor 0x8850B0), stored 0x781A62
+0x280 CSWGuiMainMenu*    VERIFIED  created 0x781590 (ctor 0x880740, size 0x1CA8), stored 0x78178A
+0x284 CSWGui3DSceneView* VERIFIED  (menu background 3D scene) - cleared in same fn
+0x320 DWORD combat-mode flag  VERIFIED  setter 0x79D6E0: nonzero => CSWCModule::0x7F6FB0 installs CSWBehaviorCameraCombat, zero => 0x7F7220 restores the normal camera behavior. Also gates combat reticle (0x74FB20). Not a "hide" flag.
+0x384 bit0, +0x37C bit2 flags (getters 0x740960 / 0x740EC0) - unidentified
```

### CSWCModule (client module, size 0x13C, vtbl 0x9A23A4)
```
+0x00  vtbl 0x9A23A4 (RTTI CSWCModule)                         VERIFIED
+0x0C  int  (init -1; 3 = ?)                                   inferred, unused
+0x10  CExoString (unknown, ctor-initialised)                  unknown
+0x38  CExoString  *** MODULE NAME ***  { char* m_sString @+0x38 ; u32 m_nLength @+0x3C }
                  Written from the server's module-load message in 0x7F3040 (0x7F31EF: `this+0x38 = <string read from msg>`), read for the
                  engine's own debug text "Module: %s" in fn 0x7AC090 (0x7AC12C: `add ecx,0x38; call CStr(0x734010)`). VERIFIED.
+0x40  Camera*  (0x268-byte Aurora Camera, created `481AC0("camera")` at 0x7F3102)                VERIFIED
+0x48  CSWCArea* (0x294 bytes, ctor 0x7A2590, RTTI-confirmed class) current area object; 0 until an area is loaded                          VERIFIED (store), meaning INFERRED
```
CExoString::CStr (0x734010) returns `m_sString` or the static empty string 0xA7EA7C when m_sString == NULL. So treat NULL as "".

## 3. Reading the active module name (resref, e.g. "204tel")

Safe sequence (32-bit, inside the game process; wrap in SEH / IsBadReadPtr or page-check each hop because the game thread may be
tearing the module down while we draw from the swap-buffer hook):
```
G   = *(u32*)RVA(0x61B4A4)           ; g_pAppManager      -> null? stop (not started / shutting down)
CL  = *(u32*)(G + 4)                 ; CClientExoApp*     -> null? stop;   optional sanity: *(u32*)CL == 0x99D684
CI  = *(u32*)(CL + 4)                ; CClientExoAppInternal* -> null? stop
MOD = *(u32*)(CI + 0x18)             ; CSWCModule*        -> null  => NO MODULE LOADED (main menu / between modules)  ; optional sanity: *(u32*)MOD == 0x9A23A4
S   = *(u32*)(MOD + 0x38)            ; char* of the CExoString -> null => name not set yet (treat as "")
LEN = *(u32*)(MOD + 0x3C)            ; length; require 0 < LEN <= 16 (a resref) and S readable; read up to LEN bytes, verify chars are [a-z0-9_]
```
Normalise to lower case. Watch the *pointer* `MOD`, too: it changes on every module load, so "module changed" = (MOD, string) differs.
Module-loaded flag = `MOD != 0`. Area-loaded flag = `MOD != 0 && *(u32*)(MOD+0x48) != 0`.
The old overlay's "+0x14 / +0x18 of CClientExoAppInternal" notes: +0x18 is confirmed (it's the CSWCModule*, the name is one more hop inside it, NOT
a string stored directly in the internal). +0x14 as a string holder is NOT confirmed.

Server-side module (CSWSModule, RTTI present) was not needed and was not traced.

## 4. Game-state flags

### 4.1 Paused  (VERIFIED storage; bit semantics partly INFERRED)
```
SV  = *(u32*)(G + 8)       ; CServerExoApp*  -> NULL means no server => not in a game (main menu)
SI  = *(u32*)(SV + 4)      ; CServerExoAppInternal*
P   = *(u8*)(SI + 0x10078) ; pause bitmask
```
`CServerExoAppInternal::GetPauseState(mask)` is 0x538CD0: `return (u8[this+0x10078] & mask) > 0`; `GetPauseType` 0x538DC0 returns 2 if bit1, else 1 if bit0, else 0;
setter 0x538ED0 (`SetPauseState(mask,on)`), toggler 0x538C20. CServerExoApp wrappers: 0x51C6B0 toggle, 0x51C720 get(mask), 0x51C740 type, 0x51C760 set.
- bit 0x01: player pause (Space / pause key handler 0x5A4D70 and 0x55F990 toggle with mask 1)  INFERRED from callers.
- bit 0x02: engine/forced pause: window de-activation/activation handler 0x40BC40 (called from WndProc 0x409CA1 and 0x40B5BD) does `SetPauseState(2,1/0)`, and the script/other code at 0x65BE70/0x660600 use mask 2. INFERRED.
Paused = (P & 3) != 0. AOB: `55 8B EC 51 89 4D FC 8B 45 FC 0F B6 88 [78 00 01 00] 0F B6 55 08 23 CA` (matches=1 @0x538CD0; offset 0x10078 is inside the pattern).

### 4.2 Main menu / GUI mode / loading (GUI manager active-panel list)  (code VERIFIED; per-state expectations INFERRED)
```
MGR = *(u32*)(CI + 0x274)       ; CSWGuiManager*
ARR = *(u32*)(MGR + 0x88)       ; CSWGuiPanel** active/visible panel array
CNT = *(u32*)(MGR + 0x8C)       ; element count   (a second array: data +0x94, count +0x98 = focus/modal stack; GetTop = fn 0x4109C0; +0x08 = focus panel)
```
Verified from `FindPanelIndex` 0x410890 (loops i<[this+0x8C], compares [this+0x88][i]) and `IsPanelActive` 0x410800; panels are inserted by
`AddPanel(panel, flags, ?)` 0x410530 / 0x410900. Each element is a CSWGuiPanel* whose first dword is its vtable.

Build-independent panel classification: `vt = *(u32*)panel; col = *(u32*)(vt-4); td = *(u32*)(col+0xC); name = (char*)(td+8)` gives
`.?AVCSWGuiMainMenu@@` etc. (RTTI is in the binary). Vtable VAs for this build, in case you prefer comparing numbers:
```
CSWGuiMainMenu 0x9A597C        CSWGuiLoadScreen 0x9A5C84      CSWGuiMainInterface (HUD) 0x99DCC4   CSWGuiInGamePause 0x9A7BAC
CSWGuiDialogCinematic 0x9A7DCC CSWGuiDialogComputer 0x9A7F3C  CSWGuiDialogLetterbox 0x9A7CBC     CSWGuiDialog 0x9A7C24 (base)
CSWGuiInGameInventory 0x9A72AC CSWGuiInGameEquip 0x9A7624     CSWGuiInGameMap 0x9A67EC            CSWGuiInGameGalaxyMap 0x9A69B4
CSWGuiInGameJournal 0x9A24DC   CSWGuiInGameOptions 0x9A701C   CSWGuiInGameAbilities 0x9A714C      CSWGuiInGameCharacter 0x9A3E7C
CSWGuiInGameAreaTransition 0x9A7A74  CSWGuiFade 0x9A044C   CSWGuiMessageBox 0x99E6A4           CSWGuiInGameGameplay 0x9A8EE4
CSWGuiInGameAutoPause 0x9A8FCC CSWGuiInGameMessages 0x99E5EC  CSWGui3DSceneView 0x9A3D34
```
Direct singletons (no scanning needed):
- Main menu showing  = `IsPanelActive(*(CI+0x280))`  i.e. the pointer CI+0x280 (CSWGuiMainMenu*) is in ARR[0..CNT). Also implied by MOD==0.
- Loading screen     = pointer `*(CI+0x278)` (CSWGuiLoadScreen*) is in ARR.
- HUD (gameplay interface) is `GuiInGame+0x98` (CSWGuiMainInterface). It is added by fn 0x7C9C40 (`AddPanel(HUD,4,1)` at 0x7C9D0F). INFERRED: HUD in ARR and no other
  full-screen panel (inventory/equip/map/journal/options/abilities/character/pause/dialog classes above) in ARR == normal gameplay.
- Pause panel pointer = `GuiInGame+0x7C`.
Where `GuiInGame = *(u32*)(CI + 0x40)`. Panel pointer table inside GuiInGame (from the panel-creation fn 0x7BE4C0; class names come from the ctor's
final vtable write, so a few that are ctor-embedded members may be mislabelled): +0x0C Equip, +0x10 Inventory, +0x18 Abilities, +0x20 Journal, +0x24 Map, +0x28 Options,
+0x40 DialogCinematic, +0x44 DialogComputer, +0x60/+0x64/+0x68 DialogLetterbox x3, +0x6C Fade, +0x78 Messages, +0x7C InGamePause, +0x94 SoloModeQuery, +0x98 MainInterface(HUD), +0x9C AreaTransition,
+0xA0/+0xA4 MessageBox, +0xAC SkillInfoBox, +0xB0 TutorialBox. Other GuiInGame fields: +0x38 = cached CSWGuiManager*, +0x3C = current dialog panel (set by 0x7BFA50, never cleared), +0x128 = panels-created flag,
+0x12C = state set by 0x7BFA20 (callers are server-message handlers; meaning not established).

AOBs: `GuiManager::FindPanelIndex` 55 8B EC 83 EC 0C 89 4D F4 8B 45 F4 8B 88 [8C 00 00 00] 89 4D FC C7 45 F8 00 00 00 00 (matches=1 @0x410890);
`IsPanelActive` 55 8B EC 51 89 4D FC 8B 45 08 50 8B 4D FC E8 ?? ?? ?? ?? 33 C9 (matches=1 @0x410800);
LoadScreen store `8B 4D ?? 8B 55 ?? 89 91 [78 02 00 00]` (matches=1 @0x781A5C); MainMenu store `89 82 [80 02 00 00] 6A 01 6A 02` (matches=1 @0x78178A).

### 4.3 In conversation / dialogue  (VERIFIED code path; runtime values INFERRED)
`CSWGuiInGame` method 0x7CEB80 = SetConversationState(int): `this+0xCC = arg; byte[0xA309BC] = (arg==1); if(arg==0){ this+0xD8=0; ... }`.
It is called with 1 at conversation start (0x545BAC inside the object function 0x545760 that loads the DLG: strings "carth", "DLG ") and from 0x5D7BAD, 0x66B590, 0x77D107; with 0 at conversation end/abort
(0x545C09, 0x5460C0, 0x54A9E9, 0x56ED5D, 0x5D763B..0x5D83B6, 0x66E782, 0x6993A0, module load 0x52FE5C, 0x7C6CBB). `GuiInGame::Update` 0x7CE3E0 (called each frame from 0x697858) early-outs when +0xCC == 0.
```
GUI = *(u32*)(CI + 0x40)         ; GuiInGame*, null-check
CONV = *(u32*)(GUI + 0xCC)       ; 0 = not in conversation; nonzero (1) = conversation/dialog mode active
(also) *(u8*)0xA309BC == 1       ; global mirror, true only for arg==1
```
AOB (SetConversationState): `55 8B EC 83 EC 24 89 4D DC 8B 45 DC 8B 4D 08 89 88 [CC 00 00 00] 83 7D 08 01` matches=1 @0x7CEB80. The global mirror is written by `0F 94 C2 88 15 ?? ?? ?? ??` (matches=1 @0x7CEB99).
Related per-conversation flags the DLG loader writes into the same GuiInGame (6C5717): +0xD8 = "AnimatedCut" (camera-animated cutscene dialogue), +0xDC = "OldHitCheck".
AOB for the AnimatedCut store: `8B 95 ?? ?? ?? ?? 8B 45 ?? 89 82 [D8 00 00 00] 8B 0D ?? ?? ?? ??` matches=1 @0x6C570E.

### 4.4 Cutscene  (partly resolved)
KOTOR II cutscenes are DLG conversations flagged AnimatedCut, so "in cutscene" = in conversation (4.3) with `*(GUI+0xD8) != 0`; the letterbox panels (CSWGuiDialogLetterbox x3 at GuiInGame+0x60/0x64/0x68) show in the ARR list.
Camera behaviour is the most direct and build-independent indicator, VERIFIED mechanism:
```
CAM  = *(u32*)(MOD + 0x40)       ; Camera* (0x268 bytes; primary vtbl 0x98C45C)
BEH  = *(u32*)(CAM + 0x1B8)      ; current behaviour object (SetBehavior=vtbl slot 31 -> 0x461600 writes [this+4+0x1B4]; GetBehavior=slot 32 -> 0x461530)
RTTI(*(u32*)BEH) -> CSWBehaviorCameraDialog (dialog camera, created by 0x7F6CA0 at conversation start, from 0x7C3F25),
                    CSWBehaviorCameraCombat (0x8E3800 via 0x7F6FB0, when combat flag CI+0x320 set),
                    CSWCameraOnAStick (normal; ctor 0x7DD380 writes vtbl 0x9A1F70 last), CSWCameraFreeLook, CSWCameraDeath, CSWCameraNavigate (0x7E3C10).
```
`0x7F7220` restores the normal behaviour (called from conversation end 0x545C86). NOT established: a separate scripted-cutscene flag without a DLG, and the Bink movie path (movies run in their own
"SWMovieWindow"/"SW Movie Player Window" class, strings at 0x985970/0x985988, so the GL overlay should not be visible there; no flag traced).

### 4.5 Loading
- No module (MOD==0) or CSWGuiLoadScreen in ARR (4.2) => loading/menu.  A fresh module load re-enters `GuiInGame::SetConversationState(0)` via 0x52FE5C (also while loading a savegame, string "modulesave"/"MODULES:").
- Area not yet created: `*(MOD+0x48) == 0`.
No dedicated "is loading" boolean was found; the panel-list test is the cleanest.

## 5. Recommended icon-visibility predicate (all reads null-checked / SEH-guarded)
```
show = MOD != 0 && *(MOD+0x48) != 0                      // module and area loaded
    && SV != 0 && (*(u8*)(SI+0x10078) & 3) == 0           // not paused
    && GUI != 0 && *(u32*)(GUI+0xCC) == 0                 // not in conversation/cutscene dialogue
    && !(LoadScreen in ARR) && !(MainMenu in ARR)
    && no CSWGuiInGame* full-screen menu panel in ARR     // optional; classify by RTTI
```
This is what the old debug diamond lacked: it must be gated by MOD!=0 etc. If the center "red diamond" does not disappear after the timer, it is
being drawn unconditionally from the proxy (not from these game flags); wire the predicate above into proxy.cpp's frame callback.

## 6. Unresolved / not established
- Role of CAppManager +0x0C/+0x10/+0x14, CClientExoAppInternal +0x14 (old notes say a module string there; not reproduced).
- Exact meaning of pause bit 0x2 beyond "engine/window pause"; whether autopause (CSWGuiInGameAutoPause, ctor 0x8E1810) uses bit 1 or 2.
- A "scripted cutscene without dialogue" flag and any Bink movie state flag.
- Per-state membership of ARR could not be observed (no game run); expectations in 4.2 are derived from code only.
- CSWSModule (server module) object location.
