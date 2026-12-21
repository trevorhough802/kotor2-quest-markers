# PROGRESS

## Environment (Phase 0, done)
- Steam KOTOR II appid 208580 (buildid 817494) at `C:\program files (x86)\steam\steamapps\common\Knights of the Old Republic II`. A separate DODI repack exists at `C:\Program Files (x86)\DODI-Repacks\...` (different exe, 4,578,816 bytes) and is NOT targeted.
- `analysis\swkotor2.exe` = copy of the Steam exe (6,588,416 bytes, SHA-256 6A522E71...BBFFEF). Not SteamStub-packed. Imports 95 OpenGL functions directly from OPENGL32.dll; frames are presented with GDI32!SwapBuffers.
- Tooling: `.venv` (pykotor 2.3.12, pefile, capstone), CMake, VS 2022 Build Tools x86. Build with `proxy\build.bat` (output `C:\kq_build`, short path needed for MSVC object-path limit). No Ghidra/IDA: RE is static via pefile+capstone.
- Game folder 3840x2160 fullscreen, V-Sync on; overlay does not change frame pacing (~61 fps).

## Milestone A (hook proof): DONE and confirmed in game
- Finding: glFinish is only called ~0.4/s in-game (NOT a frame boundary). The frame hook is the proxy's `wglSwapBuffers` export (reached once per frame, verified in log at ~61 fps, 3840x2160 viewport). No memory is written in the game.
- Proxy: `proxy\proxy.cpp` + `font5x7.h` + generated `forwarders.inc`/`opengl32.def`. 368 exports match System32 opengl32.dll exactly. Imports only KERNEL32/USER32 (static /MT).
- Overlay pass: saves/restores GL state (attribs, matrices by value, texture units 0-3, clip planes, FBO guard), SEH-guarded, stops drawing after one fault.
- Hotkeys (focus-gated, configurable in quest_markers.ini): F8 toggle, F9 reload ini, F10 debug banner, F11 matrix trace.
- User confirmed: red diamond (10 s real-time) + gold "!" marker appear, game otherwise normal. Rev 4 installed (SHA-256 87734E20...6783A5).
- Independent review (3 lenses + adversarial verify) found and fixed: matrix-stack imbalance (critical), installer backup bug. Remaining unverifiable/minor items are listed in the workflow output; GL-state leftovers (cube map, GLSL, blend equation) are unlikely in this fixed-function game.

## Milestone B1 (camera capture): IN PROGRESS, rev 5 built, NOT installed
- Rev 5 adds read-only observers on 16 matrix functions (glMatrixMode, glLoadIdentity, glLoad/MultMatrixf/d, glFrustum, glOrtho, glPush/PopMatrix, glPush/PopAttrib, glRotatef/Translatef/Scalef, glViewport): captures the perspective projection P and the camera view V (first non-identity modelview at a glPushMatrix while a perspective projection is current). F11 writes one frame's matrix-call trace to `quest_markers_trace.txt`.
- F10 banner shows CAM OK / FOVY / ASPECT / EYE and draws a self-test (3 crosses at world points ahead of the camera: green=centre, blue=right, magenta=above). If P*V is right, green sits at screen centre.
- Staged DLL: `proxy\opengl32.dll` SHA-256 3E5491CC...61A34C. Install with `scripts\install.ps1` after closing the game.
- Unproven: whether the first-push heuristic yields the true view matrix in this engine. The F11 trace is the way to check.

## Background workflow (Phase 1 RE + Phase 2 extractor), started 2026-12-19
- Run wf_20f2740d-417: extractor + 3 static-RE tracks, each independently verified. Partial outputs seen: `tools\extract_quests.py` (63 KB), `data\quests_hub.json`, `data\hub_report.md`, RE helper scripts in `re\`. Not yet verified or merged into OFFSETS.md / QUEST_REPORT.md. Check the workflow result before trusting any of it.

## Next
1. Install rev 5 (game closed); user runs F10 + F11 in a quiet scene; check log (`cam=` in heartbeat) and `quest_markers_trace.txt`.
2. Read workflow results; run verifiers' claims; write OFFSETS.md and QUEST_REPORT.md.
3. Milestone B2: NPC overhead icons for hub module 203tel/204tel/209tel once object list offsets are verified.
4. Milestone C: full extraction, README, final install/uninstall polish.

## Open risks
- Object-list RE is the hardest remaining piece; fall back to what the workflow verifies.
- Thread-safety of reading game memory from the render thread (same thread as the game's render, so low risk, but object lists may be mutated by the server thread).
