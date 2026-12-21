# Track notes: Phase 2 quest/map data extractor

Deliverables
- `tools/extract_quests.py` (run: `.venv\Scripts\python.exe tools\extract_quests.py [--modules a,b,c] [-v]`, full run ~4.5 min)
- `data/quests.json` (schema 1, 82 modules, 971 markers), `QUEST_REPORT.md` (regenerated each run)
- This file. Nothing was written inside the game folder; the script refuses output paths under it.

## Resource layout facts (verified on the installed files)
- Override: 60 files, flat; the only data override is `handmaiden.DLG` (rest are tga/gui/mdl/txt). Steam Workshop
  `steamapps/workshop/content/208580` does NOT exist (absent, so the workshop tier is implemented but empty).
- Modules/: 82 modules, each `X.rim` (ARE/GIT/IFO) + `X_s.rim` (UTC/UTD/UTP/UTW/UTT/NCS...) + `X_dlg.erf` (DLG). No `.mod` files.
  The extractor prefers `.mod` over rim/_s/_dlg if present (engine rule) but none exist here.
- The area resref is NOT always the module name. Read `module.ifo` `Mod_Entry_Area`: 004ebo->003ebo, 154har->151har,
  205tel->204tel (205tel's ARE has all-zero map points), 404dxn->400dxn, 603dan->601dan, 907mal->904mal.
- global.jrl lives in a BIF (chitin.key -> data/templates.bif style lookup; BIF index = KeyEntry.res_index). 117 categories.
- BIF lookup: `read_bif(path)` list index == `KeyEntry.res_index`; resref names are empty in the BIF itself, names come from the KEY.
- pykotor quirk: `ResRef.set_data` rejects junk values that ship in real dialogs (202tel dlg has a ResRef `\`).
  The script monkeypatches it to be lenient (in-process only).

## Data model facts (verified by reading real files)
- ARE `Map` struct fields present: MapResX, NorthAxis, WorldPt1X/Y, WorldPt2X/Y, MapPt1X/Y, MapPt2X/Y, MapZoom (no others).
  Cross-check: calibration for 201tel/203tel/204tel/209tel equals what the previous overlay's quests.json had (independent match).
  12 of 82 modules have no usable calibration (zero/degenerate): 007ebo, 107per, 205tel, 211tel, 352nar, 371nar, 421dxn,
  505ond, 510ond, 853nih, 907mal, 950cor. Flagged `calibration_valid:false`.
- GIT creature entries carry only TemplateResRef + position; Tag/Conversation/scripts come from the UTC in `_s.rim`.
  Doors/waypoints/triggers carry Tag (+LinkedToModule/LinkedTo/TransitionDestin) in the GIT; placeables get Tag from the UTP.
- DLG node fields: `Quest` (plot tag string), `QuestEntry` (stage id), `Script`/`Script2`, `ActionParam1-5(b)`, `ActionParamStrA/B`.
  Link fields: `Active`, `Active2`, `Param1-5`, `Param1b-5b`, `ParamStrA/B`, `Not`, `Not2`, `Logic` (assumed 0=AND, 1=OR; no OR case verified).
- K2 conditional scripts are PARAMETERISED (`c_global_eq` = `GetGlobalNumber(GetScriptStringParameter()) == GetScriptParameter(1)`),
  so scripts cannot be analysed without the link's parameters. Verified: link ParamStrA=203TEL_Harra, Param1=0 -> `203TEL_Harra == 0`.
- Routine ids come from pykotor `TSL_FUNCTIONS` list index: AddJournalQuestEntry=367, GetJournalEntry=369,
  GetGlobalBoolean=578, SetGlobalBoolean=579, GetGlobalNumber=580, SetGlobalNumber=581, ExecuteScript=8,
  GetScriptParameter=768, GetScriptStringParameter=831.  (The decoder reads them from the real NCS; they decoded consistently.)
- NCS: header `NCS V1.0`, `0x42`, u32 BE total size; instructions big-endian. Own disassembler (all opcodes decode to exact file end for every script scanned).
- Script-level globals use SAVEBP/RESTOREBP/CPTOPBP. BP-relative reads are treated as UNKNOWN values (BP convention not verified) - safe, never invents a constant.

## How it works
1. Resolver: Override -> Workshop -> module containers -> BIF.
2. Journal: stage ids, End flags, names, text (dialog.tlk).
3. Per module: ARE calibration, GIT instances (npc/door/placeable/trigger/waypoint), templates, transitions list, waypoint map notes.
4. NCS symbolic executor (path-merging, forks on JZ/JNZ, folds constants, resolves script parameters) turns conditional scripts into
   DNF atoms (journal range / global number compare / global bool). Unmodelled calls (GetLocalBoolean, GetGold, items, class...) become
   soft `notes`; scripts it cannot analyse become hard `review` flags (flat scan fallback; currently only huge scripts such as
   `a_give_quest_ls`, `k_batono_death` hit the state/alternative cap).
5. Dialogs: DFS from StartingList through reply/entry links accumulating Active conditions; effects = node Quest/QuestEntry and
   AddJournalQuestEntry inside node scripts (and ExecuteScript children). Minimal condition sets only (supersets pruned), max 4 variants/marker.
6. Marker type: NPC dialog effect: first stage (and no lower bound) = available; stage with End flag = turn_in; else active. Object/script effects = objective.
   Every marker also gets an implicit `journal max_stage = stage-1` so it vanishes once reached.

## Verification by hand (203tel/204tel/209tel)
- `203tel:high_stakes:10:harra`: source dlg `harra` node E12 has Quest=high_stakes/QuestEntry=10; BFS path start(c_talkedto)->E8 link `c_global_eq(203TEL_Harra,0)`->...->E12. Marker conditions match; stage 10 is the first entry in global.jrl ("Harra told you about Ramana...") => `available`.
- `204tel:czerkamain:50:204_habat` is `turn_in`: global.jrl czerkamain stage 50 has End=1. 
- `204tel:smuggling:15:smug_plant`: UTP `plant_tel002` Tag smug_plant, Conversation `plant`, dlg reply R13 Quest=smuggling/15; pos (-28.38,-28.35) equals GIT.
- `204tel:smuggling:55:med_supplies`: UTP script OnInvDisturbed=a_updatesmggling; its NCS: `GetGlobalNumber("200TEL_SmugglingM3") >= 1` then `AddJournalQuestEntry("Smuggling",55,0)` - marker has exactly that condition.
- `209tel:merc_attack:10:czerka_enter`: UTT trigger script tr_b4d4_start; NCS gates on `GetGlobalNumber("203TEL_Merc_Attack") == 2` but the AddJournal call sits in an ActionDoCommand block; the extractor flags such deferred-block calls as hard review (gating not analysed). (Earlier run mislabelled it soft; fixed.)
- Hub counts: 203tel 35 markers (33 no review flag, 30 with neither flag nor note); 204tel 30 (27/18); 209tel 20 (18/14).

## Coverage (full run, 82/82 modules, 0 failures) - see QUEST_REPORT.md
- 971 markers: 627 without hard review flags, 344 with. Of the 627, 343 carry soft notes (an ignored unmodelled condition), 284 have neither.
- Of 117 journal categories: 105 have >=1 marker without review flags (74 of those with a marker with neither flag nor note); 2 only flagged markers
  (`LightsaberQuest`, `30012`); 5 script-only (`cantinarats`, `GalacticHistory`, `PDchamp`, `traces`, `Yima`); 5 no constant reference anywhere
  (`PcForce`, `DroidEspionage`, `EscapeMiningFacility`, `ForceChain`, `JediRelics`).
- Only 45 of 82 modules produce any marker (rest are transit/ship/cutscene modules or have only script-driven quest changes).

## Known limitations (be honest when consuming)
- This is static analysis: it finds WHERE the game advances a quest, not the full quest logic. Objective hints such as "go to X" do not exist
  as data; `transitions[]` and `waypoints[]` per module are provided for hand-authoring objective/door markers. No door/transition/waypoint
  marker is generated automatically unless a quest script is attached to that object.
- Soft notes (local flags like "already talked", credits checks, item/party/class checks) are ignored for visibility: a marker can show when the game would still gate it.
- Scripts spawned creatures (CreateObject), script-started conversations (listed in report problems / `script_started_dialogs`) and placed objects not in GIT are not mapped.
- `Logic` (AND/OR) semantics for Active2 and the BP-relative global convention are unverified (no test case hit in hub modules).
- target.kind extensions `placeable` and `trigger` are used (spec only listed npc/door/transition/waypoint); a trigger with LinkedToModule would be `transition` (none had quest scripts).
- One dialog is referenced but missing: 351nar `351ycs`, 154har `sion` (reported under Problems).
- User's red-diamond complaint concerns the proxy/overlay renderer, outside this track; no proxy files touched.
