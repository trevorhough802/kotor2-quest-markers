# OFFSETS (Steam swkotor2.exe, 6,588,416 bytes, SHA-256 6A522E71...BBFFEF)

Status key: V = verified by an independent verifier (AOB re-scanned, 1 match in .text; disassembly checked), I = inferred, U = unresolved.
No ASLR / no reloc table: absolute VAs are stable. ImageBase 0x400000. All addresses are VAs. The mod only READS memory (wrap every hop in SEH, cap loops).
Full detail, struct tables and AOBs: `re/track_appmgr_module.md`, `re/track_objects.md`, `re/track_journal_map.md`. AOB scanner: `re/aob_scan.py`.

## Roots (V)
| name | VA | notes |
|---|---|---|
| g_pAppManager | 0x00A1B4A4 | written once in WinMain (0x407A7C). +4 CClientExoApp, +8 CServerExoApp |
| g_hWnd ("Render Window") | 0x00A1B484 | |
| VM global | 0x00A1B4A8 | |
| screen width / height (ints) | 0x009F42A4 / 0x009F42A8 | I-V in journal-map track |
| CClientExoApp -> internal | [[g+4]+4] | CClientExoAppInternal, 0x4DC bytes |
| CServerExoApp -> internal | [[g+8]+4] | CServerExoAppInternal, 0x1F350 bytes |

## Game state (V unless noted)
| item | where |
|---|---|
| active module resref | CSWCModule = [[[g+4]+4]+0x18]; resref CExoString at CSWCModule+0x38 (char* @0, len @4 incl. NUL) |
| module loaded | CClientExoAppInternal+0x18 != 0 |
| area loaded | CSWCModule+0x48 != 0 (CSWCArea*) |
| paused | byte [[[g+8]+4]+0x10078] |
| in conversation | CSWGuiInGame+0xCC (dword), CSWGuiInGame = [[[g+4]+4]+0x40]; mirror byte 0x00A309BC |
| cutscene (AnimatedCut) | CSWGuiInGame+0xD8 (I) |
| camera behaviour | [[CSWCModule+0x40]+0x1B8] class via RTTI (V) |
| GUI panel list | MGR=[CClientExoAppInternal+0x274]; array +0x88, count +0x8C (I) |
| loading state | U (workaround: module/area pointer null or LoadScreen panel present) |

## Server object list (V)
Chain: `si = [[[g+8]+4]` ; object array = [si+0x1005C] (CGameObjectArray, 0x2000 buckets, node {id31, obj, next}, bucket=(id&0xFFF)+((id>>31)<<12)).
Module id = [si+0x10060] (0x7F000000 = none); CSWSModule* cached at si+0x1F328; current area id = module+0x40.
CSWSArea (stored ptr p; area = p-0x120): object id list = CExoArrayList<OBJECT_ID> at area+0x194 (data) / +0x198 (count).
Per object p (id->ptr via hash): +4 id, +8 type byte, +0x18 Tag (CExoString), +0x94 float[3] position, +0xE0 HP.
Type bytes: 5 creature, 9 placeable, 10 door, 12 waypoint, 7 trigger. Creature head height = *(float*)([p+0x380]+0x14).
Party table = si+0x1F0B4 (member ids at +8). Functions (AOBs in track_objects.md section 10): GetGameObject 0x0053DFB0, GetObjectArray 0x0051C080, GetModule 0x0052F4C0, AddObjectToArea 0x00522BF0.
Validate every hop: *(u32*)(p+4)==id, type byte sane, vtable matches class (list in track file, I).

## Journal / globals / map (V except as noted)
| item | where |
|---|---|
| global variable table | si+0x100FC (accessor 0x51C890). GetGlobalBoolean 0x654740, GetGlobalNumber 0x654860, FindIndex 0x6545B0 |
| journal host | si+0x1F0B4 (accessor 0x51C8D0); list ptr at host+0x1B0 |
| GetJournalEntry VM command | **0x00681450** (verifier REFUTED the builder's 0x681350). Helpers 0x580300 and GetEntryState 0x6D0D40 are correct |
| minimap | HUD = [gui+0x98] (CSWGuiMainInterface); UpdateMinimap 0x750790; SetMinimapTexture 0x750C10 |
| area map object | area = [si+0x1F328] if [si+0x1F324]==[si+0x10060]; CSWAreaMap = [area+0x238] |
| full map panel | MAP = [gui+0x24] (I), ctor 0x893950 |
| known bad AOB offset | GetCurrentArea 0x51BD90: builder's AOB offset 0x4e was wrong per verifier. Re-derive before use |

## Threading (I)
Render, client and server update run on the main thread, so reading from the swap hook is race-free between ticks. Risks: reads during module/area load, destroyed objects. Never cache raw pointers; re-resolve ids each frame.

## Not established
Creature/door template resrefs, hostile flag, explicit dead flag, client-side object list, TLK resolution, loading flag.
