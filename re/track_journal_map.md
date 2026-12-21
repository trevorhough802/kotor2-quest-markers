# Track: journal state, global variables, area map / minimap (KOTOR2 Aspyr Steam, swkotor2.exe 6,588,416 B)

All addresses are VAs in the analysis exe (ImageBase 0x400000, .text VA 0x401000, .rdata 0x986000, .data 0x9f4000).
The exe has no relocation table and DllCharacteristics=0x8000 (no ASLR), so absolute VAs in .data/.rdata are fixed.
Everything below was derived by static disassembly (pefile+capstone) of the analysis copy. Nothing was run, nothing in the game folder was touched.
Status tags: [V] verified directly in disassembly, [I] inferred (reasonable but not proven statically), [U] unresolved.

Helpers (mine): `tools/jm/` (jmlib.py, rtti.py, vts.py, callers.py, d.py, mkaob.py, best.py, final.py, panels.py, ctrls.py).
AOB check: `tools/jm/aob.py <pattern>` prints match count over .text. `tools/jm/final.json` has the table below in machine form.

The binary has MSVC RTTI (`.?AV...` type descriptors), which gave real class names: CSWGuiMainInterface, CSWGuiInGameMap,
CSWGuiMapHider, CSWGuiInGameJournal, CSWCMapPin, CSWGuiPanel/Control/Label, CServerExoApp, CClientExoApp, CSWSArea, ...

## 0. Root globals (re-verified against old overlay notes)

| global | VA | status | evidence |
|---|---|---|---|
| g_pAppManager | 0x00A1B4A4 | [V] | written once at 0x407A7C; read everywhere as `mov reg,[0xA1B4A4]`. `[mgr+4]` = CClientExoApp*, `[mgr+8]` = CServerExoApp* (e.g. 0x580300, 0x750790 use +8 for server data, +4 for client). |
| g_hWnd | 0x00A1B484 | [V] | passed to USER32!GetDC at 0x40840F, zeroed at 0x4098AE, written at 0x408C02. |
| g_pVirtualMachine | 0x00A1B4A8 | [V] | `ecx=[0xA1B4A8]; call 0x6FDA70/0x6FD9C0` = stack pop/push in script command impls (0x67DB70, 0x681350). |
| screen width / height (ints) | 0x009F42A4 / 0x009F42A8 | [V] writes at 0x892732/0x89273D (resolution setter 0x8925F0), static init 800x600; 640x480 set at 0x892207. Used as clip bounds in 0x479460. Runtime value should equal the 3840x2160 the proxy sees [I - not observable statically]. |
| GUI design size (ints) | 0x009F4390 / 0x009F4394 | [V] constants 800/600, never written; used by CSWGuiMapHider to compute a scale `gui->word[+0x6C]/800`, `gui->word[+0x6E]/600`. |

Old note "active module name at CClientExoAppInternal+0x14/+0x18": NOT checked in this track.

Struct chain bases (all [V], from tiny accessor functions):
- `server   = *(g_pAppManager+8)` (CServerExoApp). `serverInt = *(server+4)`.
- `client   = *(g_pAppManager+4)` (CClientExoApp). `clientInt = *(client+4)`.
- accessor 0x51C890: returns `serverInt + 0x100FC` (embedded global-variable table, NOT a pointer).
- accessor 0x51C8D0: returns `serverInt + 0x1F0B4` (party-table-like host of the journal).
- accessor 0x52F4C0 (area getter, called through wrapper 0x51BD90): `if (*(serverInt+0x1F324) == *(serverInt+0x10060)) return *(serverInt+0x1F328);` otherwise it does a hash lookup. Read-only rule: use the cached pointer only when the two ids match, else skip the frame.
- accessor 0x73FEA0: returns `*(clientInt+0x274)` = GUI scene object; it has words at +0x6C/+0x6E (render size) [I: width/height].
- 0x73F870 -> 0x78C330: `GuiInGame = *(clientInt+0x40)` [V] (this is the `this` passed to the panel-creating function 0x7BE4C0).

## 1. Global variables (global booleans / numbers) - item 4b

Implementation found via the script-command executor 0x67DB70 (`ExecuteCommand` for opcodes 0x242 = GetGlobalBoolean and 0x244 = GetGlobalNumber; it does `[0xA1B4A4]->+8 -> 0x51C890 -> GetBoolean 0x654740 / GetNumber 0x654860`). [V]
Error strings confirm the semantics: "Script var BOOLEAN '%s' not in catalogue!" (0x9984F8), "Script var NUMBER '%s' not in catalogue!" (0x998544), LOCATION (0x998590), "... not a NUMBER!" etc.

Table object `GV = serverInt + 0x100FC` (class not in RTTI; call it CSWGlobalVariableTable). Layout:

| offset | type | meaning | status |
|---|---|---|---|
| +0x0000 + i*0x18, i in [0,0x93D) | struct[0x93D] | open-addressed hash table of 2365 slots, stride 0x18 | [V] (0x6545B0 loops `(i+1)%0x93D`) |
| slot+0x00 | char[0x16] | variable name, NUL-terminated; slot unused if first byte == 0. Names >= 0x16 chars are rejected at load (0x653F7D). | [V] |
| slot+0x16 | uint16 | `info`: type = info>>14 (0=BOOLEAN, 1=NUMBER, 2=LOCATION, 3=STRING), index = info & 0x3FFF | [V] (0x654740/0x654860/0x654970 and the save routine 0x655010 switch table at 0x65567C) |
| GV+0xDDB8 | bit array | boolean values. For index k: `byte=*(GV+0xDDB8+(k>>3)); value=(byte>>(7-(k&7)))&1` (MSB-first) | [V] 0x654670 |
| GV+0xDE29 | uint8[k] | number values, one unsigned byte per variable (0..255) | [V] 0x654860 `mov dl,[ecx+edx+0xDE29]` |
| GV+0xE214 | 0x18 * k | location values (position+facing) | [V] copy in 0x655010 |
| GV+0xEB74 | CExoString(8) * k | string values (at most 7 fit before 0xEBAC) | [V] stride 8; count limit [I] |
| GV+0xEBAC | uint32[256] | CRC-like table used by the name hash (0x654210; each char passed through toupper 0x920830, so lookup is case-insensitive) | [V] |

Name compare is `0x734F60` -> CRT 0x9370C7 (stricmp-style, uses the locale flag at 0xA801E8) [I: case-insensitivity inferred from toupper in the hash].
CExoString = `{char* str; uint32 len_including_NUL}` [V] (0x733570).

Sanity: 904 boolean bits (0x71 bytes) and 1000 number bytes are the save-buffer sizes in 0x655010 [V], so index range is bool < 904, number < 1000.

Safe read sequence (no calls into the engine, render-thread only):
1. `mgr=*(0xA1B4A4)`; null-check; `server=*(mgr+8)`; `serverInt=*(server+4)`; `GV=serverInt+0x100FC`.
2. Do NOT call the hash; just scan i=0..0x93C: `p=GV+i*0x18; if (p[0]==0) continue; name=(char*)p; info=*(uint16*)(p+0x16)`. Build a name->(type,index) map once (re-scan when the module changes; a save load rewrites it).
3. Read the value: BOOLEAN -> bit formula above; NUMBER -> `*(uint8*)(GV+0xDE29+idx)`.
4. Wrap every deref in SEH or `VirtualQuery` checks; abort frame if serverInt==0 (main menu / loading).
Cheap alternative that reuses engine code: `thiscall GetBoolean(GV, CExoString* name, int* out)` = 0x654740 and `GetNumber(GV, CExoString*, uint8* out)` = 0x654860 (ret 8). Not recommended from the render hook (touches engine state only read-only, but safer to scan memory yourself).

Unverified/limits: the game also keeps per-object local variables (not part of this track). Plot/quest scripts commonly use globals named like `K_...`, `001EBO_...`; the names come from the module scripts, not from the exe - the table is the only complete list at runtime.

## 2. Journal state - item 4a

Command executor for GetJournalEntry is 0x681350 (calls `0x580300` then `0x6D0D40(plotId)` and pushes the int via 0x6FD9C0). AddJournalQuestEntry executor is 0x66C160 (0x6D0DB0 = add/update entry; also writes sort-order/date/time). [V]
Journal save/load use field names JNL_Entries (0x9954C8), JNL_PlotID (0x9954AC), JNL_State (0x9954A0), JNL_Date (0x995494), JNL_Time (0x995488), JNL_SortOrder (0x9954B8) [V], which match the in-memory entry fields.

Chain (all [V]):
```
mgr      = *(0xA1B4A4)
server   = *(mgr+8);  serverInt = *(server+4)
host     = serverInt + 0x1F0B4            ; accessor 0x51C8D0
list     = *(host + 0x1B0)                ; lazily allocated by 0x5F7AE0 (new 0xC bytes) -> may be NULL
entries  = *(list + 0)  ; count = *(list + 4)  ; (cap at +8, [I])
entry[i] = entries + i*0x3C
```
Entry layout (0x3C bytes):

| offset | type | meaning | status |
|---|---|---|---|
| +0x00 | CExoString | (unknown string) | [U] |
| +0x08 | CExoString | (unknown string, likely comment/title) | [U] |
| +0x10 | int | JNL_Date (calendar day) | [V] (0x5F7B80 writes +0x10 as JNL_Date) |
| +0x14 | int | JNL_Time (ms-of-day) | [V] |
| +0x18 | CExoString {char*,uint32} | plot id = quest TAG (matches global.jrl category Tag) | [V] |
| +0x20 | int | JNL_State = current entry id inside that category | [V] (GetEntryState 0x6D0D40 returns `[+0x20]` for the entry whose +0x18 string matches; returns 0 if absent) |
| +0x24 | int (init -1) | [U] (probably sort/priority) |
| +0x28 | uint16 (init 0xFFFF) | [U] |
| +0x2C | uint32 flags | bit 8 (0x100) set in AddJournal when arg flag, see 0x6D0DB0 | [I] |

Quest metadata comes from the data file, not from memory: `global.jrl` (ResType JRL) lives in `data\dialogs.bif` (pykotor `Installation.resource("global", ResourceType.JRL)`, 87,040 bytes, 117 quests). Each quest: `tag` (== plot id string in entry+0x18), `plot_index`, `priority`, `name` (TLK strref), entries with `entry_id` (== entry+0x20 state) and `end` flag. A quest is "active" when it is present in the list and the entry whose id == state has `end == False`; finished when `end == True`. Verified this load path in Python only (read-only).

Safe read: as above, null-check `list`, bound `count` (sanity: 0 <= count <= 2000), compare plot-id strings with `strcmp` after checking `len` > 0 and pointer readable. Entries are appended in the order they were added; there is no hash.

AOB-friendly anchor functions: see table (0x5F7AE0, 0x6D0D40, 0x580300).

## 3. GUI manager and panels - item 5 (GUI side)

`GuiInGame = *(clientInt + 0x40)` [V]. Creation function `0x7BE4C0` (this=GuiInGame; guarded by `[this+0x128]`) allocates all panels. Panel pointer slots (each store immediately follows the matching constructor call) [V]:

| GuiInGame offset | class | ctor |
|---|---|---|
| +0x0C | CSWGuiInGameEquip | 0x8A92D0 |
| +0x10 | CSWGuiInGameInventory | 0x8A6170 |
| +0x14 | CSWGuiInGameCharacter | 0x84C3A0 |
| +0x18 | CSWGuiInGameAbilities | 0x8A25C0 |
| +0x1C | CSWGuiPartySelection | 0x89CF30 |
| +0x20 | CSWGuiInGameJournal | 0x7FAE60 |
| +0x24 | CSWGuiInGameMap (full-screen area map, GUI file "map_p") | 0x893950 |
| +0x28 | CSWGuiInGameOptions | 0x8A1170 |
| +0x80 | CSWGuiInGameGalaxyMap | 0x8973D0 |
| +0x98 | CSWGuiMainInterface (the always-on HUD, contains the minimap) | 0x747210 |
| +0x78 | CSWGuiInGameMessages ; +0x7C CSWGuiInGamePause ; +0x9C AreaTransition ; +0xB8 StatusSummary | |

The first 8 slots are also the menu index array: `0x7D0760` (SwitchMenu(old,new), lazily creates panel `new` and tears down `old`) uses `this[0xC + idx*4]`, idx 0..7 = Equip, Inventory, Character, Abilities, PartySelection, Journal, Map, Options. [V]

Full-map-open detection [V for the fields, I for the exact semantics]:
- `0x7C9DF0` = ShowInGameMenu(idx) (plays "k_sup_guiopen"): stores `this+0x2C = idx` (valid 0..7) and sets `this+0x30 = 1`.
- `0x7CA060` = HideInGameMenu: sets `this+0x30 = 0` (only writer of 0 in the 0x7C9xxx-0x7D0xxx range).
- 0x7CA230 / 0x7CA3C0 = next/previous menu (wrap 8->0 / 0->7).
- So: `fullMapOpen = (*(GuiInGame+0x30) != 0) && (*(GuiInGame+0x2C) == 6)`; journal open = same with `== 5`. Any `+0x30 != 0` means a full-screen menu is covering the HUD: hide the minimap overlay.

Common panel/control base (CSWGuiObject/Panel/Control share it) [V unless noted]:
- `+0x00` vtable; `+0x04` extent: int left, +0x08 top, +0x0C width, +0x10 height (loaded from GFF EXTENT/LEFT/TOP/WIDTH/HEIGHT by 0x40E2C0; copied by Paint 0x40EC90).
- `+0x18` parent control, `+0x1C` owning scene/panel (word at +0x6C/+0x6E = view size), `+0x20` focused control (panel), `+0x24/+0x28` child array/count (panel), `+0x48` flags dword: bit1 (0x2) = visible/enabled for drawing (UpdateMinimap sets/clears it), bit6 (0x40) is checked at the top of Panel::Paint, bit0 selects "absolute" vs 640x480-centered placement (0x40EAE0: `x - (screenW-640)/2`) [I: exact bit names].
- CSWGuiLabel/Control size 0x148; GUI vtable slot +0x04 = SetPosition/SetExtent(int* rect), +0x38 = Paint(float) [V by use in 0x750790].
- Clipping is done with `0x479460(x,y,w,h, color*, flag, alpha)` which pushes a nested scissor entry (entry origin is the sum of parent origins) and calls the imported GL function at 0x98636C (glScissor, with y flipped using screen-height-based stack base 0xA309CE). So child coordinates drawn inside a clipped panel are relative to the panel's origin. [V for flow, I for "origin accumulation" across the HUD]

### 3.1 Minimap (inside CSWGuiMainInterface, `HUD = *(GuiInGame+0x98)`)

Controls loaded by name in the ctor 0x747210 (offsets are member offsets inside HUD) [V]:
| name | HUD offset |
|---|---|
| LBL_MAPBORDER | +0x596C |
| LBL_MAP (the scrolling map texture label) | +0x5AB4 |
| LBL_ARROW (player arrow) | +0x5BFC |
| BTN_MINIMAP | +0x5D5C |
| LBL_MAPVIEW (a temporary: its extent is copied, see below) | extent copied to +0x5D44 |

Cached minimap geometry (written once in the ctor at 0x7486DE..0x74871E) [V]:
- `HUD+0x5D44..0x5D50` = LBL_MAPVIEW extent = **minimap viewport rect {left +0x5D44, top +0x5D48, width +0x5D4C, height +0x5D50}** (ints). This rect is what UpdateMinimap (0x750790) passes to the scissor routine 0x479460, so it is in the same pixel space as the engine's clip rect (top-left origin, y down; GL scissor flips y). [V flow, I that it needs no extra scaling at the 3840x2160 setting]
- `HUD+0x5D54` = LBL_MAP width (original), `HUD+0x5D58` = LBL_MAP height (original).
- Visibility: bit1 of `*(HUD+0x5AB4+0x48)` (= HUD+0x5AFC) is set while a map is shown, cleared when there is no area map (0x750790 clears bit1 on LBL_MAP, LBL_MAPBORDER and BTN_MINIMAP when `*(server_area+0x238)==0` or the client has no player flag). BTN_MINIMAP flags at HUD+0x5DA4, LBL_MAPBORDER at HUD+0x59B4.

Placement math, from UpdateMinimap (0x750790, called every frame from HUD Paint 0x74B3F0) [V]:
```
areaMap = *(area + 0x238)            ; see section 4
(pxX,pxY) = areaMap->GetPartyPx(0)   ; leader map pixels in the 588x294 virtual grid
X = round(pxX * HUD[0x5D54] / 588.0) ; Y = round(pxY * HUD[0x5D58] / 294.0)
z = *(float*)(areaMap+0x14)          ; zoom (= 1/ARE MapZoom)
LBL_MAP.left = round(view.w/2 - X*z) ; LBL_MAP.top = round(view.h/2 - Y*z)   (relative to the viewport rect)
LBL_MAP size  = (round(z*HUD[0x5D54]), round(z*HUD[0x5D58]))   (set in 0x750C10)
```
So the player is always drawn at the exact centre of the viewport rect and the map is NOT rotated with the camera; the arrow (LBL_ARROW) is rotated: `0x5F7170` (heading, degrees) is stored at `HUD+0x5C7C` [I: that offset is LBL_ARROW+0x80, rotation field]. Screen position of any other map-pixel point (mx,my) in the minimap:
```
sx = view.left + view.w/2 + (mx - pxX) * HUD[0x5D54] * z / 588.0
sy = view.top  + view.h/2 + (my - pxY) * HUD[0x5D58] * z / 294.0
```
(clip to the view rect). [I: derived from the code above, texture draw orientation not rendered/verified at runtime.]
The texture name is `"lbl_map" + areaResRef` (format string 0x993220; set by 0x750C10 using the CResRef at `area+0x30` [V string use, I that +0x30 is a 16-byte CResRef]). Example string in .rdata: "lbl_mapm28aa".
Practical alternative for the exact on-screen rectangle without any scaling uncertainty: have the proxy intercept `glScissor` (imported at 0x98636C in the game, but the game calls it through the OpenGL32 import so your opengl32.dll proxy sees it) and match the call whose width/height equal `HUD+0x5D4C/0x5D50` - that is the minimap viewport in device pixels. [I]

## 4. Area map object (calibration, player position, heading) - item 5 (map side)

`areaMap = *(area + 0x238)` where `area` is the server area from 0x52F4C0 (cache check described in section 0). [V] (0x750790, 0x895CC0, 0x53A8B0, 0x751230 all read `[area+0x238]`.) May be NULL; the object is "valid" when `*(areaMap+4) != 0`.

Class not in RTTI (call it CSWAreaMap). Layout, all [V] from setter 0x5F6B90 (called by the ARE loader 0x523870 with the ARE `Map` struct fields MapResX, NorthAxis, MapZoom, MapPt1X/1Y/2X/2Y, WorldPt1X/1Y/2X/2Y):

| offset | type | meaning |
|---|---|---|
| +0x00 | uint32* | fog-of-war "revealed" bit array (words); bit index = (resX+1)*gy + gx on a grid of resX x resY cells |
| +0x04 | int | number of words in the bit array (0 => map data not present) |
| +0x08 | int | resX (ARE MapResX, clamped 1..0x58 = 88) |
| +0x0C | int | resY = round(resX*294/588) >= 1 |
| +0x10 | int | NorthAxis (0..3) |
| +0x14 | float | 1 / MapZoom |
| +0x18 | float | world units per map pixel, X |
| +0x1C | float | world units per map pixel, Y |
| +0x20 | float | world X at map pixel 0 (origin X) |
| +0x24 | float | world Y at map pixel 0 (origin Y) |
| +0x28 + 4*i (i<3) | int | party member i map-pixel X (-1 if not on map) |
| +0x34 + 4*i (i<3) | int | party member i map-pixel Y |
| +0x40 + 4*i (i<3) | float | party member i heading in degrees (see below) |

Calibration (ARE `MapPt1X/Y`, `MapPt2X/Y` are 0..1 fractions; the loader multiplies X by 588.0 and Y by 294.0 and adds 0.5 -> ints, so the virtual map-pixel space is **588 x 294**, constants at 0x9931F0 / 0x9931E0): [V]
- scaleX = (WorldPt2X - WorldPt1X)/(MapPt2X_px - MapPt1X_px), scaleY likewise; originX = WorldPt1X - MapPt1X_px*scaleX; originY = WorldPt1Y - MapPt1Y_px*scaleY. NorthAxis pre-processing of the 4 world values: axis 3 swaps X/Y of both points and negates the first of each pair; axis 1 negates all; axis 2 swaps and negates the second of each pair (0x5F6C8E..0x5F6D4E).
- **World -> map pixel** (`0x5F7060(this=areaMap, float wx, wy, wz, int* outX, int* outY)`, [V]): apply the same NorthAxis swap/negate to (wx,wy) [axis 1: (x',y')=(-wx,-wy); axis 2: (wy,-wx); axis 3: (-wy,wx); axis 0: unchanged], then `px = round((wx' - areaMap[+0x20]) / areaMap[+0x18] + 0.5)`, `py = round((wy' - areaMap[+0x24]) / areaMap[+0x1C] + 0.5)`; returns 0 and writes -1,-1 if outside [0,588]x[0,294]. A mod can call this thiscall directly (read-only) or re-implement it; the axis table above is what 0x5F7060 does at 0x5F707E-0x5F70E1, so re-implementing is straightforward; calling the engine function (no side effects) is the alternative.
- Map pixel to the full-map panel: see 4.1.

Party positions and headings are refreshed by `0x53A8B0` (CSWSArea::UpdateMapPartyPositions, per-frame): for each party member `m` of the client party table (`*(clientInt+0x270)`, count at +0, element stride 0x88 with the object id at +0x24, resolved via 0x7E5DA0), it reads `m+0x24` = world position (x,y,z floats) and `m+0x30` = facing vector (x,y,z floats), stores the map pixel at areaMap[+0x28/+0x34 + 4*i] (0x5F7280) and the heading at areaMap[+0x40 + 4*i] (0x5F7300 -> 0x5F7170). [V]
Heading formula (0x5F7170 + atan2 helper 0x515D50): `deg = atan2(fy, -fx) * 57.29578 + {axis0:0, axis1:180, axis2:90, axis3:270}` [V constants 0x98C258/0x98BD90/0x98C250]. This is the player-heading source the engine itself uses on the maps. Index 0 = party leader (the player-controlled character) [I: party table order].
Safe read: `px = *(int*)(areaMap+0x28)`, `py = *(int*)(areaMap+0x34)` (if either == -1, hide the overlay), `heading = *(float*)(areaMap+0x40)`. These are updated every frame by the engine, so no need to call anything. For raw world coordinates use the leader object: position floats at `member+0x24`, facing at `member+0x30` where `member` comes from the client party table (see above) [V offsets, the CSWC object lookup 0x7E5DA0 not further analysed].

### 4.1 Full map screen (CSWGuiInGameMap, `MAP = *(GuiInGame+0x24)`)
- Created from GUI "map_p" (0x9A67E0). Control members [V] (offset inside MAP): LBL_Map +0x68 (extent at +0x6C..+0x78: left,top,width,height), LBL_Area +0x1B0, LBL_MapNote +0x2F8, BTN_EXIT +0x440, BTN_UP +0x610, BTN_DOWN +0x7E0, LBL_BAR1..5 +0x9B0.., LBL_TITLE +0x1018. Map notes (waypoint "MapNote"/"MapNoteEnabled"/"HasMapNote" GFF fields, strings at 0x997DFC..) are drawn by CSWGuiInGameMap/MapHider.
- The fog overlay painter CSWGuiMapHider (0x895CC0) shows how to map a world point to the full map: `(px,py)=areaMap->WorldToMapPx(member+0x94...)` (note: this routine reads the position of a different object type at +0x94) then multiplies by the label scale `[view/800]` computed from `*(clientInt+0x274)` word fields. The exact full-map screen transform (label extent vs 588x294) was not fully traced: **[U]** treat `MAP+0x6C..0x78` (LBL_Map extent) as the rectangle that spans map pixels (0..588, 0..294) and verify at runtime (e.g. the leader's own px,py must land on the drawn arrow). Marker placement for the full map = `LBL_Map.left + px*LBL_Map.w/588`, `LBL_Map.top + py*LBL_Map.h/294` [I].

## 5. AOB signatures (each verified: exactly 1 match in .text of analysis exe; scanner = tools/jm/aob.py / final.py)

`offset` = distance from AOB match start to the function start (match - offset = function). `??` = rel32 call/jump operands and absolute data addresses.

| function | func VA | AOB (match count 1 each) | AOB offset from func start |
|---|---|---|---|
| journal-list accessor, reads g_pAppManager (global VA is the u32 at match+0x0A) | 0x580300 | `55 8B EC 83 EC 08 89 4D F8 A1 ?? ?? ?? ?? 8B 48 08 89 4D FC 8B 4D FC E8 ?? ?? ?? ?? 8B C8 E8 ?? ?? ?? ?? 8B E5 5D C3` | 0 |
| GetGlobalVarTable (serverInt+0x100FC) | 0x51C890 | `55 8B EC 51 89 4D FC 8B 45 FC 8B 40 04 05 FC 00 01 00 8B E5 5D C3 CC CC CC CC CC CC CC CC CC CC 55 8B EC 51 89 4D FC` | 0 (the +0x100FC immediate is at match+0x0E) |
| GetJournalHost (serverInt+0x1F0B4) | 0x51C8D0 | `55 8B EC 51 89 4D FC 8B 45 FC 8B 40 04 05 B4 F0 01 00 8B E5 5D C3 CC CC CC CC CC CC CC CC CC CC 55 8B EC 51 89 4D FC` | 0 |
| GetGlobalBoolean(table, CExoString*, int*) | 0x654740 | `89 4D DC 8B 45 08 50 8B 4D DC E8 ?? ?? ?? ?? 89 45 F0 8B 4D 0C C7 01 00 00 00 00` | 0x25 |
| GetGlobalNumber(table, CExoString*, uint8*) | 0x654860 | `89 4D DC 8B 45 08 50 8B 4D DC E8 ?? ?? ?? ?? 89 45 F0 8B 4D 0C C6 01 00 83 7D F0 00` | 0x25 |
| FindIndex(name) hash lookup | 0x6545B0 | `55 8B EC 83 EC 0C 89 4D F4 8B 45 08 50 8B 4D F4 E8 ?? ?? ?? ?? 89 45 FC 8B 4D FC 6B C9 18 8B 55 F4 0F BE 04 0A 85 C0` | 0 |
| GetGlobalLocation | 0x654970 | `E8 ?? ?? ?? ?? 83 C4 0C C7 45 FC FF FF FF FF 8D 4D E0 E8 ?? ?? ?? ?? EB 48 8B 4D F0` | 0xB9 |
| VM exec GetGlobalBoolean/Number | 0x67DB70 | `64 A3 00 00 00 00 89 4D CC 8D 4D E8 E8 ?? ?? ?? ?? C7 45 FC 00 00 00 00 C6 45 F3 00` | 0x1F |
| journal list lazy getter (list at host+0x1B0) | 0x5F7AE0 | `33 C5 50 8D 45 F4 64 A3 00 00 00 00 89 4D E8 8B 45 E8 83 B8 B0 01 00 00 00 75 47` | 0x19 |
| GetEntryState(plotId) | 0x6D0D40 | `83 C1 18 E8 ?? ?? ?? ?? 85 C0 74 11 8B 4D FC 6B C9 3C 8B 55 F0 8B 02 8B 44 08 20` | 0x41 |
| VM exec GetJournalEntry | 0x681350 | `E8 ?? ?? ?? ?? 85 C0 75 0A B8 2F F8 FF FF E9 ?? ?? ?? ?? 8B 0D ?? ?? ?? ?? 89 4D EC` | 0x13 |
| VM exec AddJournalQuestEntry | 0x66C160 | `50 83 EC 5C A1 ?? ?? ?? ?? 33 C5 50 8D 45 F4 64 A3 00 00 00 00 89 4D 9C 8D 4D E4` | 0x10 |
| ShowInGameMenu(idx) | 0x7C9DF0 | `50 83 EC 40 A1 ?? ?? ?? ?? 33 C5 50 8D 45 F4 64 A3 00 00 00 00 89 4D B4 8B 45 B4` | 0x10 |
| HideInGameMenu | 0x7CA060 | `55 8B EC 83 EC 2C 89 4D D4 8B 45 D4 83 B8 28 01 00 00 00 0F 84 ?? ?? ?? ?? 8B 0D ?? ?? ?? ?? 8B 51 04 89 55 F8 8B 4D F8` | 0 |
| SwitchMenu(old,new) | 0x7D0760 | `50 83 EC 70 A1 ?? ?? ?? ?? 33 C5 50 8D 45 F4 64 A3 00 00 00 00 89 4D A8` | 0x10 |
| clientInt -> GuiInGame (+0x40) trampoline | 0x78C330 | `55 8B EC 51 89 4D FC 8B 45 FC 8B 48 40 E8 ?? ?? ?? ?? 8B E5 5D C3 CC CC CC CC CC CC CC CC CC CC 55 8B EC 6A FF` | 0 (the +0x40 byte is at match+0x0C) |
| GetGuiScene ([[this+4]+0x274]) | 0x73FEA0 | `55 8B EC 83 EC 08 89 4D F8 8B 45 F8 8B 48 04 8B 91 74 02 00 00 89 55 FC 8B 45 FC 8B E5 5D C3 CC 55 8B EC 51 89 4D FC` | 0 |
| CSWGuiMainInterface ctor | 0x747210 | `68 ?? ?? ?? ?? 64 A1 00 00 00 00 50 81 EC 28 06 00 00 A1 ?? ?? ?? ?? 33 C5 89 45 E8` | 0x05 |
| MainInterface::UpdateMinimap | 0x750790 | `55 8B EC 81 EC B4 00 00 00 89 8D 58 FF FF FF A1 ?? ?? ?? ?? 8B 48 04 89 4D B0 8B 4D B0 E8 ?? ?? ?? ?? 89 45 F8` | 0 |
| MainInterface::SetMinimapTexture (lbl_map%s) | 0x750C10 | `A1 ?? ?? ?? ?? 33 C5 50 8D 45 F4 64 A3 00 00 00 00 89 4D 84 C7 45 D8 00 00 00 00` | 0x14 |
| UpdateMapPartyPositions | 0x53A8B0 | `55 8B EC 83 EC 20 89 4D E0 A1 ?? ?? ?? ?? 8B 48 04 89 4D E8 8B 4D E8 E8 ?? ?? ?? ??` | 0 |
| AreaMap::WorldToMapPx | 0x5F7060 | `55 8B EC 83 EC 14 89 4D EC D9 45 08 D9 5D FC D9 45 0C D9 5D F8 8B 45 EC 83 78 10 03` | 0 |
| AreaMap::SetData | 0x5F6B90 | `55 8B EC 83 EC 24 89 4D F0 83 7D 08 00 75 05 E9 ?? ?? ?? ?? 83 7D 0C 58 7F 06` | 0 |
| AreaMap::GetPartyPx(idx,&x,&y) | 0x5F7350 | `55 8B EC 51 89 4D FC 8B 45 FC 33 C9 3B 48 04 1B D2 F7 DA 75 04 33 C0 EB 3E` | 0 |
| AreaMap::GetHeadingAngle(vec3) | 0x5F7170 | `55 8B EC 83 EC 0C 89 4D F8 8D 45 08 50 E8 ?? ?? ?? ?? 83 C4 04 D9 5D FC 8B 4D F8` | 0 |
| AreaMap::GetSize | 0x5F7010 | `55 8B EC 51 89 4D FC 8B 45 FC 33 C9 3B 48 04 1B D2 F7 DA 75 04 33 C0 EB 26 8B 45 08` | 0 |
| server area getter (cache at +0x1F328) | 0x52F4C0 | `55 8B EC 83 EC 0C 89 4D F4 8B 45 F4 8B 4D F4 8B 90 24 F3 01 00 3B 91 60 00 01 00` | 0 |
| PushScissor (-> glScissor) | 0x479460 | `55 8B EC 83 EC 70 83 3D ?? ?? ?? ?? 00 74 07 33 C0 E9 ?? ?? ?? ?? 8B 45 08 03 45 10` | 0 |

Not signable by unique bytes: 0x51BD90 (wrapper `ecx=[ecx+4]; call 0x52F4C0`) has 76 identical siblings - use 0x52F4C0 instead.

Practical use of these AOBs: each AOB gives you a *code* address whose immediate operands contain the offsets above (e.g. `05 FC 00 01 00` = +0x100FC), so a self-checking loader can (1) find 0x51C890 via AOB and read the u32 at match+0x0E, (2) find 0x580300 via AOB and read g_pAppManager from match+0x0A, and refuse to run if either differs from the documented value.

## 6. Recommended per-frame read sequence for the overlay (all read-only, render thread)

1. `mgr=*(u32*)0xA1B4A4`; require `mgr!=0`. `client=*(mgr+4)`, `server=*(mgr+8)`; `clientInt=*(client+4)`, `serverInt=*(server+4)`; bail on any NULL (main menu / loading).
2. `gui=*(clientInt+0x40)`; if `*(gui+0x30)!=0` => full-screen menu: hide minimap markers; if also `*(gui+0x2C)==6` => full map open (draw markers on full map), `==5` journal.
3. Area: `if (*(serverInt+0x1F324)==*(serverInt+0x10060)) area=*(serverInt+0x1F328) else skip`. `areaMap=*(area+0x238)`; require `areaMap && *(areaMap+4)`.
4. Player: `px=*(int*)(areaMap+0x28); py=*(int*)(areaMap+0x34); heading=*(float*)(areaMap+0x40)`; skip if px==-1.
5. Quest state: journal list per section 2; global variables per section 1 (cache name->index maps; refresh on module change).
6. Minimap: `hud=*(gui+0x98)`; require `(*(u32*)(hud+0x5AFC)&2)`; view rect = ints at hud+0x5D44/48/4C/50; `W0=*(int*)(hud+0x5D54)`, `H0=*(int*)(hud+0x5D58)`, `z=*(float*)(areaMap+0x14)`. Marker (mx,my) => section 3.1 formulas. World->map via 0x5F7060 on `areaMap` (read-only) or re-implemented from section 4.
7. Convert GUI pixel to GL window pixels: GL y = screenH - y (the engine does `glScissor(x, base_h - y - h, w, h)`); screen size from 0x9F42A4/0x9F42A8 (cross-check with the proxy's viewport).

## 7. Unresolved / not proven (plain statement)
- Journal entry +0x00/+0x08 strings and +0x24/+0x28/+0x2C semantics.
- Exact semantics of panel flag bits at +0x48 (bit1=visible is solid; bit0/bit6/bit7 inferred).
- Whether HUD extents (HUD+0x5D44..) are in raw screen pixels at 3840x2160 or in a scaled coordinate space: the code passes them straight to the scissor push (which compares against the real screen size 0x9F42A4/8), so raw pixels is the best reading, but this was not observed at runtime. The glScissor interception in the proxy is the recommended runtime cross-check.
- Full-map screen transform (section 4.1) not traced to the final draw call; `[U]`.
- Direction of the heading zero (which compass direction 0 deg is) and sign convention of map Y on screen are not verified at runtime.
- The `CSWAreaMap` class has no RTTI; its name is mine. Same for CSWGlobalVariableTable and the "journal host".
- Active module name (old note +0x14/+0x18 of CClientExoAppInternal) was not examined.
