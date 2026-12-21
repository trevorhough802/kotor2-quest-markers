# Track: area object / creature list (server side) - KOTOR II Aspyr Steam x86

Binary: analysis/swkotor2.exe (SHA-256 6A522E71...BFFEF), ImageBase 0x400000, no relocs, no ASLR
(DllCharacteristics 0x8000, empty reloc dir) => all absolute VAs below are fixed at runtime.
Method: pefile + capstone, MSVC debug-like codegen (almost no inlining, tiny accessor functions), RTTI present.
Helpers: re/relib.py, re/rtti.py, re/obj_aob.py, re/obj_aob_verify.py.
"V" = verified from disassembly of >=1 reader/writer, "I" = inferred, "U" = unresolved.
Nothing here required running the game or touching the game folder.

## 0. Bottom line
Pure data-structure traversal (no engine calls) IS feasible and is the recommended approach.
Chain (all pointer reads, 32-bit):

    mgr    = *(u32*)0x00A1B4A4                    ; g_pAppManager (V, 2 writers: ctor site 0x407A7C, clear)
    srv    = *(u32*)(mgr + 8)                     ; CServerExoApp*  (V)
    sint   = *(u32*)(srv + 4)                     ; CServerExoAppInternal* (size 0x1F350) (V)
    arr    = *(u32*)(sint + 0x1005C)              ; CGameObjectArray* (V)   [GetObjectArray 0x51C080]
    modid  = *(u32*)(sint + 0x10060)              ; current CSWSModule object id, 0x7F000000 = none (V)
    players= *(u32*)(sint + 0x10064)              ; CExoLinkedList* of CSWSPlayer* (V)
    party  =  sint + 0x1F0B4                      ; CSWPartyTable embedded in the internal (V)
    cached module : if *(u32*)(sint+0x1F324)==modid -> CSWSModule* = *(u32*)(sint+0x1F328)  (V, 0x52F4C0)
    cached area   : *(u32*)(sint+0x1F32C)=last looked-up area id, *(u32*)(sint+0x1F330)=its CSWSArea* (V, 0x537BE0)

Current area id (two independent sources, both V):
  * CSWSModule+0x40 = area object id (module saves it as Mod_Area_list/ObjectId, 0x55C9B7; loader 0x55A5F0 sets it)
  * creature+0x90 = id of the area the creature is in (LoadCreature "AreaId" -> +0x90, 0x5741A3)
area -> object list: `CSWSArea+0x194` = CExoArrayList<OBJECT_ID> (see 3). Each id -> CGameObject* via the hash table (see 2).

## 1. Basic types (V unless noted)
* OBJECT_ID = u32. 0x7F000000 = invalid / "assign new". Server ids are small counters; list bit31 selects the 2nd half of the table.
* CExoString = 8 bytes { char* m_sString @0 ; u32 m_nBufferLength @4 }. Length INCLUDES the trailing NUL (ctor 0x733570: len=strlen+1).
  Empty = {NULL,0}. Read: if ptr && len>1 -> bytes ptr[0..len-2] (always bound by len, cap at e.g. 256).
* CResRef = 16 raw bytes (zeroed by 0x7107F0, memset(this,0,0x10)), NOT guaranteed NUL terminated (16-char names).
* CExoArrayList<T> = { T* data @0 ; i32 size @4 ; i32 alloc @8 } (ctor 0x84A640 zeroes +0,+4,+8).
* CExoLinkedList = 4 bytes { Internal* @0 }. Internal = { Node* head @0 ; Node* tail @4 ; u32 count @8 } (0x739D30, add-tail 0x739E60).
  Node = { Node* prev @0 ; Node* next @4 ; void* data @8 } (GetNext 0x73A050 = node->next; data = node+8).
* CExoLocString = 8 bytes { Internal* @0 ; i32 strref @4 (-1 = none) }  (ctor 0x735240).
  Internal (0xC) = { CExoLinkedList list @0 ; u32 count @4 ; u32 @8 }. Each list data item (0xC) = { i32 stringId @0 ; CExoString text @4 }
  (stringId = languageId*2 + gender; first node is enough for English). If the string only has a strref (very common for
  stock NPC/placeable names) the list is empty and the text lives in dialog.tlk (U: TLK table location not traced in this track).

## 2. Object lookup by id = hash table, traversable without calls (V)
`CGameObjectArray` (0x18 bytes, ctor 0x53D690(flag); the server one is built with flag=1 at 0x531B32 -> 0x2000 buckets):
```
+0x00 Node** buckets      ; 0x2000 pointers (flag!=0) (alloc 0x8000 bytes, zeroed). (flag==0: 0x1000 buckets)
+0x04 u32 nextId0, +0x08 u32 nextId1       ; id allocators (0x53DD20 uses +4 / +0xC)
+0x0C u32 downId0, +0x10 u32 downId1       ; init 0x7FFFFFFF
+0x14 u32 flag
Node { u32 id31 @0 (= id & 0x7FFFFFFF) ; CGameObject* obj @4 ; Node* next @8 }   ; chain sorted by id, size 0xC
bucket index = (id & 0xFFF) + ((id >> 31) << 12)
```
Lookup (== engine fn CGameObjectArray::GetGameObject 0x53DFB0, __thiscall, this=array, args (OBJECT_ID id, CGameObject** out), ret 8,
returns AL: 0 = found, 1 = not found):
```
n = buckets[(id&0xFFF) + ((id>>31)<<12)]; while (n) { if (n->id31 == (id & 0x7FFFFFFF)) return n->obj; n = n->next; } return NULL;
```
Full enumeration of every server object (no area needed) = walk all 0x2000 buckets. Count of chain entries must be bounded (e.g. <= 100000).
IMPORTANT pointer adjust: the CGameObject* stored in the table is the *CGameObject sub-object*:
| type (obj+8) | class | stored ptr p | derive full object |
|---|---|---|---|
| 3 | CSWSModule | module+0x1C | module = p-0x1C (vslot 0x20 of p's vtable does the same) |
| 4 | CSWSArea | area+0x120 | area = p-0x120 (vslot 0x28) |
| 6 | CSWSItem | item+0x10 | CSWSObject fields are relative to p itself; item = p-0x10 |
| 5,7,9,10,11,12,13,14,16 | creature,trigger,placeable,door,AoE,waypoint,encounter,store,sound | = object | p IS the CSWSObject |
Engine wrappers (CServerExoApp, thiscall, arg id, return typed ptr or NULL; each = GetGameObject + type-byte check + virtual cast):
0x51C0E0 item(slot 0x38), 0x51C100 creature(0x30), 0x51C120 area(0x28), 0x51C140 trigger(0x40), 0x51C160 placeable(0x48),
0x51C180 store(0x64), 0x51C1A0 door(0x18), 0x51C1C0 AoE(0x50), 0x51C1E0 waypoint(0x58), 0x51C200 encounter(0x5C), 0x51C220 sound(0x68).
We never call them (read-only mod).

## 3. Area object list (V)
CSWSArea (this = `area`, size 0x338, ctor 0x521360, main vtable 0x992FA8; sub-objects: +0x104 vtable 0x992FA0, +0x120 CGameObject vtable 0x992F2C):
```
+0x120 CGameObject sub-object (vtable 0x992F2C; id @ +0x124, type byte @ +0x128 = 4)
+0x110 CResRef area resref (e.g. "203tel") (V: module save copies these 16 bytes as Area_Name from area+0x110, 0x55C968)
+0x194 CExoArrayList<OBJECT_ID> m_aGameObjects : u32* data @+0x194, i32 count @+0x198, i32 alloc @+0x19C
```
`+0x194` holds EVERY object currently in the area, kept sorted ascending by object X (binary search 0x522AF0 compares obj+0x94 floats;
insert 0x522BF0 = CSWSArea::AddObjectToArea(id, flag); remove 0x523090). Its 10 callers are the per-class AddToArea methods of
creature(0x568BD0), placeable(0x5F2A80), item(0x600EB0), door(0x617190), trigger(0x61E260), encounter(0x623940), waypoint(0x628B30),
sound(0x62A250), store(0x62B870), AoE(0x62C800) => contains creatures, doors, placeables, waypoints, triggers, encounters, AoEs, stores,
sounds and floor items. SaveArea (0x529DD0) iterates this exact array and splits by type via virtual casts => confirms semantics.
Do NOT assume the PC is excluded: PCs are skipped by SaveArea only through stats->IsPC.

Safe iteration (all reads guarded): `n = *(i32*)(area+0x198); if (n<0||n>0x4000) bail; for i<n: id=data[i]; p=lookup(id); validate p (below)`.
Validation per object p: p non-null & readable; *(u32*)(p+4)==id (V: ctor 0x53D660 stores id at +4); type=*(u8*)(p+8) in the table in 4; for
type 5/7/9/10/11/12/13/14/16 additionally *(u32*)p == the class vtable (list in 5) - vtable abs VAs are fixed (no ASLR).

## 4. Object type byte (V: set by each ctor through 0x53D660 / 0x53E830; byte table at 0x994470..)
3 module, 4 area, 5 creature, 6 item, 7 trigger, 9 placeable, 10 door, 11 area-of-effect, 12 waypoint, 13 encounter, 14 store, 16 sound object.
(1,2,8,15 exist in the constant table at 0x994470 but no server class using them was found: U.) `type` byte is the cheap discriminator; the
engine itself compares against these same bytes (e.g. 0x537C4C).

## 5. Server class vtables (RTTI-derived, V by scanning COL->type descriptor; used for validation)
CSWSCreature 0x994F5C | CSWSPlaceable 0x996A34 | CSWSDoor 0x99770C | CSWSTrigger 0x997884 | CSWSEncounter 0x9979DC | CSWSWaypoint 0x997D1C |
CSWSSoundObject 0x997E54 | CSWSStore 0x998004 | CSWSAreaOfEffectObject 0x99814C | CSWSItem sub 0x9972CC (main 0x9973B0) |
CSWSArea sub 0x992F2C (main 0x992FA8) | CSWSModule sub 0x99493C (main 0x9949B0) | CSWSPlayer 0x998318 (not a CGameObject) | CServerExoApp 0x992398.
Client mirrors exist (CSWCCreature 0x99EE14, CSWCPlaceable 0x9A37B4, CSWCDoor 0x9A54FC, CSWCTrigger 0x9A565C, CSWCArea 0x99FBE0, CSWCModule 0x9A23A4,
CSWCItem 0x9A2748, CSWCAreaOfEffectObject 0x9A921C ...) and use the SAME id (client objects are created for each server id) - client list not traced here.

## 6. Per-object fields
### CSWSObject common (p = pointer from the table; creature/door/placeable/waypoint/trigger/...; item: relative to item+0x10)
| off | type | meaning | status |
|---|---|---|---|
| +0x00 | u32 | vtable | V |
| +0x04 | u32 | OBJECT_ID | V (0x53D660) |
| +0x08 | u8 | type byte (4) | V |
| +0x0C | CExoLocString | default localized name (creature/placeable/door/trigger/waypoint override via vslot 0x8C, see below) | V (GetLocName 0x53EF50 returns this+0xC) |
| +0x18 | CExoString | **Tag** | V (placeable save 0x5F18D9, creature GetTag 0x6B6B30 = creature+0x18, placeable load writes +0x18 from "Tag") |
| +0x20 | CResRef | unknown 16-byte resref slot of CSWSObject (setter 0x53EFD0, no static callers) | U what it holds; do NOT treat as template resref |
| +0x90 | u32 | id of containing area (init 0x7F000000) | V for creatures (0x5741A3 "AreaId"), I for other types |
| +0x94 | float[3] | **world position X,Y,Z** | V (ctor zero-inits, area list sorted by +0x94) |
| +0xA0 | float[3] | orientation vector | V (ctor) |
| +0xE0 | i32 | current HP (vslot 0x9C GetCurrentHitPoints(1) returns (i16)+0xE0, arg!=1 returns +0xE0 + +0xE8) | V (0x5413C0) |
| +0xE4 | i32 | max HP | V (LoadCreature writes HitPoints->+0xE4) |
| +0xE8 | i32 | temp/bonus HP | V |
| +0xEC | u32 | Commandable (0x53FCC6 load / 0x53FD1C save) | V |
| +0xF0 | u32 | IsDestroyable | V (creature save 0x5745BE) |
| +0xF4 | u32 | IsRaiseable | V |
| +0xF8 | u32 | DeadSelectable | V |
| +0xFC | u8/u32 | **Plot** flag | V (placeable save 0x5F1971, creature GetPlot via +0x24 chain 0x6B41F3) |
Dead/alive: CSWSObject has no confirmed explicit "dead" bool in this pass. Use HP: `*(i32*)(p+0xE0) <= 0` = dead (I; matches engine HP getter).
Hostile: not a single flag. FactionID is `stats+0x78` (V); hostility = reputation(faction pair) -> U (needs faction table walk; skip, or call-free
approximation: compare with PC faction and treat as unknown).
### CSWSCreature (type 5, ctor 0x561F30, size 0x1220, vtable 0x994F5C)
| off | type | meaning | status |
|---|---|---|---|
| +0x1198 | CSWSCreatureStats* | stats object (back pointer stats+0x24 -> creature) | V (0x5632FA, SaveArea 0x52A067) |
| +0x1184 | u16 | appearance.2da row (Appearance_Type) | V (SetAppearanceDimensions reads word [+0x1184]) |
| +0x380 | float-struct* | appearance dimensions block (see below), NULL-check! | V |
| +0x11AC,+0x11FC | u32 | two "skip" flags checked by SaveArea (0 => normal) | V read, meaning U |
| +0x510/+0x511 | u8 | DetectMode / StealthMode | V |
| +0x53C | u32 | CreatureSize | V |
Stats (CSWSCreatureStats, size ~0x23x): +0x24 CSWSCreature* owner (V) | +0x34 CExoLocString FirstName (V) | +0x3C CExoLocString LastName (V) |
+0x58 CExoLocString Description (V) | +0x64 u8 Gender (V) | +0x6C u32 **IsPC** (V, 0x6B3D91 save, 0x6B0150 load) | +0x78 u32 FactionID (V) |
LoadCreature (0x6B123B) also stores Appearance_Type as a u16 at +0x194 of whichever object its local holds (U which); the engine's dimension code reads creature+0x1184, use that.
Display name for a creature = stats FirstName (+LastName) (vslot 0x8C of the creature returns stats+0x34 when stats!=NULL, else obj+0xC; V 0x5632F0).
Appearance dimension block pointed to by creature+0x380 (all floats, filled from appearance.2da, V 0x57FCE0):
+0x04 PERSPACE | +0x08 CREPERSPACE | +0x10 CAMERASPACE (else = +0x08) | **+0x14 HEIGHT** (default 1.0f) | +0x18 hitdist (default const at 0x98C014).
=> head/height offset above `pos` : use `*(float*)(*(u32*)(creature+0x380) + 0x14)` (appearance based, pure read). The 2DA column index globals
are 0xA0FDD4 HEIGHT, 0xA0FDD8 hitdist, 0xA0FDE8 PERSPACE, 0xA0FDA0 CREPERSPACE, 0xA0FD9C CAMERASPACE, 0xA0FD98 CameraHeightOffset (V from loader 0x6E7C70).
HEIGHT units are the 2DA value (meters-like); whether the engine's head sits at exactly HEIGHT is I. Bounding-box alternative lives on the client
aurora model (CSWCCreature -> CAurObject) - not traced here.
### Other types (V, from save/load code)
* placeable (9, 0x1xxx class, vtable 0x996A34): LocName CExoLocString @+0x268 (GetLocName vslot returns it), TemplateResRef CResRef @+0x3D0 (V 0x5EF6AB),
  Useable u8 @+0x380, Static @+0x3F0.
* door (10): LocName @+0x3EC, LinkedTo CExoString @+0x3D8, LinkedToFlags u8 @+0x3D4, TransitionDestination CExoLocString @+0x418.
* trigger (7): LocName @+0x268 (shares placeable's getter 0x61E090).
* waypoint (12): LocalizedName @+0x278; HasMapNote @+0x268 (nonzero), MapNoteEnabled u8 @+0x26C, MapNote CExoLocString @+0x270 (V 0x62914F..0x6291A9).
  Waypoints carry the Tag used by journal/quest scripts and exist for map notes => good marker candidates.
* template resref of creatures/doors/waypoints: NOT retained on the object (creature loader reads TemplateResRef only to spawn; V 0x5260B6, 0x5260DA).
  Treat as U / unavailable. Tag is the stable identifier.

## 7. Player / party access (V)
* PC creature (currently controlled): players list `L = *(u32*)(sint+0x10064)` (CExoLinkedList). first = `*( *( *( *(L)+0 ) ) +8 )` i.e.
  `head=*(*(L)+0); player=*(head+8)`; **creature id = *(u32*)(player+0x38)** (CSWSPlayer+0x38; assigned at 0x63066E from new creature id; used at 0x5FE519).
  then lookup(id) as creature. Single-player => one entry. (Also: any creature with stats->IsPC (+0x6C)!=0 is the player character record.)
* CSWPartyTable (embedded at sint+0x1F0B4, ~0x25C bytes; ctor-less, also seen as `this` in 0x5FBF60 load, 0x5FB1A0 save):
  +0x00 i32 member count | +0x04 i32 puppet count | +0x08 u32[count] member OBJECT_IDs (IsMember 0x5FAFD0 loops this array) |
  +0x10 u32[3] puppet ids (overlaps tail of members; members<=2 non-PC companions) | +0x1C u32[12] NPC slot object ids (GetSlot 0x5FDBF0) |
  +0x4C u32[12] NPC available | +0x7C u8[12] NPC selectable | +0x114 i32 leader slot index (compared with slot index in 0x5FE3B0) |
  +0x118 i32 controlled-NPC slot index (-1 = controlling the PC) | +0x240 CExoString PC name.
  Party member ids are server OBJECT_IDs, look them up like any object. Exact semantics of +8 vs +0x1C (who is in the active party) are I:
  +8[] are the active non-PC members, +0x1C[] are all 12 recruitable slots.

## 8. Strings of interest
Tag read: `s=*(CExoString*)(p+0x18)`; `if (s.ptr && s.len>1) text = s.ptr[0..s.len-2]`.
Template resref (placeable only): 16 raw bytes at p+0x3D0.
Area resref: 16 raw bytes at area+0x110. Module name string: not in this track (notes' CClientExoAppInternal+0x14/+0x18 are NOT verified here).

## 9. Thread safety
* Game logic (CServerExoApp update), client update and rendering all run in the main game thread (the Aurora loop; the object array/area list
  code has no locks - no EnterCriticalSection around AddObjectToArea/GetGameObject, V by disassembly).
* Worker threads in this exe (CreateThread sites 0x4097F8->0x409550 (cursor/splash), 0x40C94B->0x40D430 (movie/event), 0x7114AB->0x7112F0 (logger
  worker on global 0xA1B490), 0x73D12A->0x73D060 (service worker on 0xA7EA8C)): none touch g_pAppManager/CGameObjectArray (V for the four procs' first
  60 bytes; I overall).
* The glFinish/glFlush/SwapBuffers hook is therefore called on the SAME thread that mutates the tables, between game ticks => no data race (I).
  Residual risks: (a) reads during module/area load (loading screen draws inside the loader): module id may be 0x7F000000, area ptr null, list partly built
  -> validate every hop, (b) object destruction during area unload leaves dangling ids - the hash lookup returns NULL, so always re-lookup each frame
  and never cache raw object pointers, (c) wrap reads in SEH (__try) or ReadProcessMemory-style checks, cap loop counts (area list <= 0x4000, bucket chain <= 64,
  buckets 0x2000), validate vtable/id/type before trusting fields.

## 10. Function addresses + AOBs (each AOB verified to match exactly ONE location in .text of the analysis exe, overlapped scan; ?? = rel32/abs operand)
Constants inside AOBs (e.g. 5C 00 01 00 = 0x1005C) are intentionally kept so the mod can also read them from the match.
| name | VA | calling conv. | AOB | matches |
|---|---|---|---|---|
| CServerExoApp::GetObjectArray (-> sint+0x1005C) | 0x0051C080 | thiscall | `55 8B EC 83 EC 08 89 4D F8 8B 45 F8 8B 48 04 8B 91 5C 00 01 00` | 1 |
| CServerExoApp::GetPartyTable (sint+0x1F0B4) | 0x0051C8D0 | thiscall | `55 8B EC 51 89 4D FC 8B 45 FC 8B 40 04 05 B4 F0 01 00` | 1 |
| CServerExoApp::GetPlayerList (sint+0x10064) | 0x0051C2A0 | thiscall | `55 8B EC 83 EC 08 89 4D F8 8B 45 F8 8B 48 04 8B 91 64 00 01 00` | 1 |
| CGameObjectArray::GetGameObject(id,&out) | 0x0053DFB0 | thiscall, ret 8, AL 0=found | `55 8B EC 83 EC 18 89 4D E8 8B 45 08 25 FF FF FF 7F` | 1 |
| CServerExoAppInternal::GetModule | 0x0052F4C0 | thiscall | `55 8B EC 83 EC 0C 89 4D F4 8B 45 F4 8B 4D F4` | 1 |
| CServerExoAppInternal::GetAreaByGameObjectID(id) | 0x00537BE0 | thiscall, ret 4 | `55 8B EC 83 EC 0C 89 4D F4 8B 45 F4 8B 88 2C F3 01 00` | 1 |
| CSWSArea::AddObjectToArea(id,flag) | 0x00522BF0 | thiscall, ret 8 | `55 8B EC 6A FF 68 ?? ?? ?? ?? 64 A1 00 00 00 00 50 83 EC 40 A1 ?? ?? ?? ?? 33 C5 50 8D 45 F4 64 A3 00 00 00 00 89 4D B8 A1 ?? ?? ?? ?? 8B 48 08 89 4D CC` | 1 |
| CSWSArea::FindInsertIndexByX (reads g_pAppManager) | 0x00522AF0 | thiscall, ret 8 | `55 8B EC 83 EC 24 89 4D DC A1 ?? ?? ?? ?? 8B 48 08 89 4D E4` | 1 |
| CGameObject ctor(type,id) | 0x0053D660 | thiscall, ret 8 | `55 8B EC 51 89 4D FC 8B 45 FC C7 00 ?? ?? ?? ?? 8B 4D FC 8B 55 0C` | 1 |
| CSWSObject ctor | 0x0053E830 | thiscall | `55 8B EC 6A FF 68 ?? ?? ?? ?? 64 A1 00 00 00 00 50 83 EC 50 A1 ?? ?? ?? ?? 33 C5 50 8D 45 F4 64 A3 00 00 00 00 89 4D A4 8B 45 0C` | 1 |
| CSWSCreature::SetAppearanceDimensions | 0x0057FCE0 | thiscall | `55 8B EC 83 EC 78 89 4D 88 D9 05 ?? ?? ?? ??` | 1 |
| CSWSObject::GetCurrentHitPoints (vslot 0x9C) | 0x005413C0 | thiscall, ret 4 | `55 8B EC 51 89 4D FC 83 7D 08 01 75 0E` | 1 |
| CSWSCreatureStats::GetTagPtr | 0x006B6B30 | thiscall | `55 8B EC 51 89 4D FC 8B 45 FC 8B 40 24 83 C0 18` | 1 |
| CSWPartyTable::IsMember(id) | 0x005FAFD0 | thiscall, ret 4 | `55 8B EC 83 EC 08 89 4D F8 C7 45 FC 00 00 00 00 EB 09 8B 45 FC 83 C0 01 89 45 FC 8B 4D F8 8B 55 FC 3B 11 7D 18` | 1 |
| CSWPartyTable::GetNPCSlotIndex(id) | 0x005FDBF0 | thiscall, ret 4 | `55 8B EC 83 EC 08 89 4D F8 81 7D 08 00 00 00 7F 75 05` | 1 |
| CAppManager ctor (creates g_pAppManager object, size 0x20) | 0x00401730 | thiscall | `55 8B EC 6A FF 68 ?? ?? ?? ?? 64 A1 00 00 00 00 50 83 EC 34 A1 ?? ?? ?? ?? 33 C5 50 8D 45 F4 64 A3 00 00 00 00 89 4D D0 8B 45 D0` | 1 |
**g_pAppManager = 0x00A1B4A4 (V)**: via the FindInsertIndexByX AOB above, the imm32 at `match+10` is the address of the global (reads 0x00A1B4A4 from the
analysis exe). CAppManager layout (V): +4 sub-object (8 bytes), +8 CServerExoApp*, +0xC/+0x10 two 0x184-byte objects, +0x14 0x3C-byte object, +0x18 GetTickCount() at startup.
Window handle near 0xA1B484 is NOT part of this track (unverified).
CServerExoApp = { vtable 0x992398 @0 ; CServerExoAppInternal* @4 }.

## 11. Suggested read-only enumeration (pseudo-code)
```
mgr=*(u32*)G; if(!mgr) return; srv=*(u32*)(mgr+8); si=*(u32*)(srv+4); arr=*(u32*)(si+0x1005C); buckets=*(u32**)arr;
modid=*(u32*)(si+0x10060); if(modid==0x7F000000) return;
mod = lookup(modid) - 0x1C ; areaid = *(u32*)(mod+0x40);  (or pc creature+0x90)
areaP = lookup(areaid) ; if (areaP && *(u8*)(areaP+8)==4) area = areaP-0x120;
list=*(u32**)(area+0x194); n=*(i32*)(area+0x198);
for i<n: id=list[i]; p=lookup(id); if(!p||*(u32*)(p+4)!=id) continue; t=*(u8*)(p+8);
   pos=(float*)(p+0x94); tag=*(CExoString*)(p+0x18); hp=*(i32*)(p+0xE0);
   if(t==5){ st=*(u32*)(p+0x1198); fn/ln=st+0x34/+0x3C; isPC=*(u32*)(st+0x6C); dim=*(u32*)(p+0x380); head=dim?*(float*)(dim+0x14):1.0f; }
```

## 12. Not established (and what was ruled out)
* Template resref of creatures/doors/waypoints (not stored on object; only placeable +0x3D0).
* Hostile/reputation flag and an explicit dead boolean (HP<=0 used instead; faction id at stats+0x78 only).
* TLK strref -> text resolution, client-side (CSWC*) object list and aurora bounding box.
* Appearance_Type loader 0x6B123B writes a u16 at +0x194 of an object not pinned down; creature+0x1184 is the field the engine reads (V via 0x57FCE0).
* Module name string and window handle global (other tracks).
