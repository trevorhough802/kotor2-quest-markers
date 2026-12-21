# Handoff: integrating the KOTOR II Quest Markers mod into a modernization pack

Paste this whole file to the other Claude session. It is self-contained.

## What the mod is
A read-only runtime overlay for the Steam (Aspyr) build of Star Wars: KOTOR II (Win32 x86, `swkotor2.exe`, 6,588,416 bytes, ImageBase 0x400000, non-ASLR). It shows:
- "!" / "?" icons above NPC heads and on doors/placeables/triggers,
- a quest tracker panel (top right; click a quest to track it; F6 cycle, F7 hide),
- a 3D compass arrow at top-centre with the distance and quest name,
- hand-written sub-steps ("Step: ...") and routes through area exits (shuttles, doors).
It never writes game memory, never patches `swkotor2.exe`, saves, Override or archives. It only reads.

## Files (the author's working folder is the project source: `proxy/`, `tools/`, `data/`, `scripts/`)
Installed into the game folder:
- `opengl32.dll` - the overlay. It is an OpenGL proxy: forwards all 368 exports to System32\opengl32.dll and draws at `wglSwapBuffers`.
- `quests.json` - all quest data (~3 MB, 82 modules, ~1,065 markers, 90 hand-written steps). Human-editable; F9 reloads in game.
- `quest_markers.ini` - settings and hotkeys (F8 overlay, F9 reload, F10 debug, F11 matrix trace, F6, F7).
- `quest_markers.log` - log (appends).
Source layout: `proxy/proxy.cpp` (core), `proxy/quest_engine.inc` (JSON, journal/global state, routing), `proxy/ui_draw.inc` (font atlas, HUD, tracker, compass), `proxy/forwarders.inc` (347 naked trampolines), `tools/extract_quests.py` (generates quests.json from game files, read-only), `data/manual_steps.json` (hand-written steps), `scripts/install.ps1` / `uninstall.ps1` (reversible, back up displaced files), `OFFSETS.md` (verified memory offsets), `test/test_engine.cpp` (offline harness).
Build: `proxy\build.bat` (CMake + VS 2022 BuildTools, builds in `C:\kq_build`; delete `C:\kq_build\bin\opengl32.dll` first). Offline test: compile `test\test_engine.cpp` with `cl /EHsc /MT` and run against `data\quests.json`.

## THE integration problem you must solve first: `opengl32.dll` name clash
KOTOR II renders with OpenGL. ReShade (OpenGL mode) installs as `opengl32.dll` in the game folder. So does this mod, and so do most other GL wrappers. Only one file can have that name.
Current state of this mod: `LoadReal()` in `proxy/proxy.cpp` (~line 194) always loads `C:\Windows\System32\opengl32.dll`. **It does NOT chain-load another wrapper yet.** Do this:
1. Add a config key `ChainDll=` (ini) naming a renamed wrapper, e.g. `opengl32_reshade.dll`. In `LoadReal()`, try that file in the game folder first (LoadLibrary by full path), else fall back to System32. Resolve every forwarded and hand-written export from whichever module loaded. Verify `wglSwapBuffers`, `wglGetProcAddress`, `wglMakeCurrent`, `wglCreateContext`, `glGetString` all resolve.
2. Install order: rename ReShade's `opengl32.dll` to `opengl32_reshade.dll`, then ours is `opengl32.dll`, chain-loading ReShade. Draw order then is: game -> our overlay (at our `wglSwapBuffers`, before forwarding) -> ReShade's present. Consequence: ReShade effects will also be applied to our HUD. If that is unwanted (blur, bloom, film grain on the tracker), reverse the chain (ReShade outermost = ours inside means our UI is under its effects) or draw after ReShade by hooking differently. Test both and pick; document the result.
3. Update `scripts/install.ps1` to do the rename/backup and `uninstall.ps1` to undo it. Keep install reversible and back up anything displaced.
4. ReShade also hooks `SwapBuffers`/`wglSwapBuffers`, and may add its own overlay. Confirm no double hooking of the window procedure (our `KqWndProc` wraps the game window once, guarded by `g_gameWnd`).

## DLSS / other graphics layers
I could not verify how "DLSS" would work on a 2005 OpenGL game; do not assume. DLSS needs a D3D11/D3D12/Vulkan pipeline with motion vectors and depth. The pack's author must tell you what is actually used (e.g. a GL-to-Vulkan/D3D translation layer such as zink/ANGLE-style wrappers, or a frame-generation or upscaling injector). If the game ends up running through a translation layer, then `opengl32.dll` may no longer be the frame hook and our overlay will need a new hook point (the presented swapchain). Treat that as a separate port: keep `quest_engine.inc` (pure logic, no GL) and rewrite the draw backend. Do not guess; test.

## Constraints that must still hold (from the mod's rules)
- NEVER modify `swkotor2.exe`, saves, Override, or base archives from this mod. (The user's live exe may carry byte-preserving 4K cutscene hex edits; its SHA-256 can differ from vanilla; do not abort on that. Verify with AOB signatures, not a hash.)
- Keep the 60 FPS / V-Sync cap. Higher frame rates trigger KOTOR II's movement-lock bug. Frame generation or uncapped upscalers can break this; keep the game's simulation capped. (The log once showed fps 145 at 4K; cause not yet found, not confirmed to be this mod.)
- Keep G-Sync behaviour and the window/resolution settings unchanged.
- Crisp UI at 4K (3840x2160), lower resolutions and Windows DPI scaling. The overlay scales with `k` = viewport height / 1080.
- Read-only against game memory. No writes.

## Compatibility with existing KOTOR II mods
- Override-folder and TSLPatcher mods change game data, not memory layout. This mod reads the live journal and objects by verified offsets, and `quests.json` was extracted from the base game files. **Mods that add or change quests, areas, modules, tags or journal entries will not be known to `quests.json`.** To support them, re-run `tools/extract_quests.py` pointed at the modded game folder (read-only) and add mod steps to `data/manual_steps.json` (format: `{module, quest, kind(npc|placeable|door|trigger), tag, min_stage, max_stage, text}`; every tag must exist in the area's object list `data/inv/<module>.txt`, produced by `tools/dump_inventory.py`).
- Restored-content mods (TSLRCM) add many modules and quests: they need a fresh extraction. Run the extractor, review the report, and re-run the offline test.
- Mods that replace `swkotor2.exe` with a patched exe (widescreen, 4K, etc.): the memory offsets (`g=*(0xA1B4A4)` etc.) are for the Steam exe; re-verify with `OFFSETS.md` before shipping against any other exe.

## Known limitations / unfinished
- No area map or minimap icons yet (planned; map calibration data is already in `quests.json`).
- Markers mean "where stage N is set" and can occasionally be stale; hand-written steps cover only quests that were researched (65 quests have none).
- Routes through script-driven exits need an entry in `MANUAL_EXITS` in the extractor (232tel shuttle done; 18 more found automatically).
- Click-to-track and the font rebuild after area changes were not exhaustively tested.
- DLSS/translation layers: untested.

## Suggested plan for the other session
1. Read `OFFSETS.md`, `proxy/proxy.cpp` (hook section), `scripts/install.ps1`.
2. Implement `ChainDll` and the install/uninstall changes. Build. Offline-test.
3. Install with ReShade in the chain, ask the user to launch, check the overlay draws, ReShade works, and fps stays capped.
4. Only then look at the DLSS-style layer, one change at a time, keeping every step reversible.
