// KOTOR II quest markers - Milestone A (hook proof), revision 2.
// Win32/x86 opengl32.dll proxy. Forwards all exports to System32\opengl32.dll.
//
// READ-ONLY with respect to the game: no writes to swkotor2.exe, its IAT, or any game data.
// The frame hook is the wglSwapBuffers export of this proxy: the game's SwapBuffers call
// reaches opengl32's export table once per frame, so overriding the export (draw, then
// forward to the real function) needs no memory patching. glFinish is only called rarely
// by this game (~0.4/s in-game) and is NOT a usable frame boundary.

#define WIN32_LEAN_AND_MEAN
// NOGDI removes the wgl* prototypes from wingdi.h, which would clash with our export
// trampolines of the same names. We call no GDI/WGL API directly.
#define NOGDI
#include <windows.h>
#include <math.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <string>
#include <vector>
#include <unordered_map>

#include "font5x7.h"

// ---- GL constants (subset) ----
#define GL_VIEWPORT        0x0BA2
#define GL_PROJECTION_MATRIX 0x0BA7
#define GL_MODELVIEW_MATRIX  0x0BA6
#define GL_PROJECTION      0x1701
#define GL_MODELVIEW       0x1700
#define GL_TEXTURE_2D      0x0DE1
#define GL_LIGHTING        0x0B50
#define GL_CULL_FACE       0x0B44
#define GL_DEPTH_TEST      0x0B71
#define GL_BLEND           0x0BE2
#define GL_FOG             0x0B60
#define GL_ALPHA_TEST      0x0BC0
#define GL_SCISSOR_TEST    0x0C11
#define GL_STENCIL_TEST    0x0B90
#define GL_DITHER          0x0BD0
#define GL_COLOR_LOGIC_OP  0x0BF2
#define GL_CLIP_PLANE0     0x3000
#define GL_SRC_ALPHA       0x0302
#define GL_ONE_MINUS_SRC_ALPHA 0x0303
#define GL_QUADS           0x0007
#define GL_FRONT_AND_BACK  0x0408
#define GL_FILL            0x1B02
#define GL_ACTIVE_TEXTURE  0x84E0
#define GL_TEXTURE0        0x84C0
#define GL_FRAMEBUFFER_BINDING 0x8CA6
#define GL_ALL_ATTRIB_BITS 0xFFFFFFFFu

// ---- Real function pointers + forwarding trampolines ----
// Each trampoline is a naked jmp through its pointer, so stdcall args and the return
// address are untouched.
#define DEF_TRAMP(n) \
    static FARPROC p_##n = nullptr; \
    extern "C" __declspec(naked) void __cdecl n(void) { __asm { jmp dword ptr [p_##n] } }

#include "forwarders.inc"
FWD_LIST(DEF_TRAMP)

// Functions we implement ourselves instead of forwarding (see "Hooked exports" below).
// Keep in sync with the hooked list used to generate forwarders.inc.
#define MANUAL_LIST(X)                                                                                         \
    X(glFinish) X(glFlush) X(wglSwapBuffers) X(wglSwapLayerBuffers) X(wglSwapMultipleBuffers)                  \
    X(glMatrixMode) X(glLoadIdentity) X(glLoadMatrixf) X(glLoadMatrixd) X(glMultMatrixf) X(glMultMatrixd)      \
    X(glFrustum) X(glOrtho) X(glPushMatrix) X(glPopMatrix) X(glPushAttrib) X(glPopAttrib) X(glRotatef)         \
    X(glTranslatef) X(glScalef) X(glViewport)
#define DECL_PTR(n) static FARPROC p_##n = nullptr;
MANUAL_LIST(DECL_PTR)

typedef void (__stdcall *PFN_v)(void);
typedef unsigned int (__stdcall *PFN_GetError)(void);
typedef void (__stdcall *PFN_GetIntegerv)(unsigned int, int*);
typedef void (__stdcall *PFN_Enable)(unsigned int);
typedef void (__stdcall *PFN_MatrixMode)(unsigned int);
typedef void (__stdcall *PFN_Ortho)(double, double, double, double, double, double);
typedef void (__stdcall *PFN_PushAttrib)(unsigned int);
typedef void (__stdcall *PFN_BlendFunc)(unsigned int, unsigned int);
typedef void (__stdcall *PFN_Begin)(unsigned int);
typedef void (__stdcall *PFN_End)(void);
typedef void (__stdcall *PFN_GetFloatv)(unsigned int, float*);
typedef void (__stdcall *PFN_LoadMatrixf)(const float*);
typedef void (__stdcall *PFN_Color4f)(float, float, float, float);
typedef void (__stdcall *PFN_Vertex2f)(float, float);
typedef void (__stdcall *PFN_ColorMask)(unsigned char, unsigned char, unsigned char, unsigned char);
typedef void (__stdcall *PFN_PolygonMode)(unsigned int, unsigned int);
typedef void (__stdcall *PFN_ActiveTexture)(unsigned int);
typedef PROC (__stdcall *PFN_GetProcAddress)(const char*);

#define GL_(T, n) ((PFN_##T)p_##n)

// ---- State ----
static HMODULE g_realGL = nullptr;
static bool g_ready = false;
static char g_dir[MAX_PATH] = {0};
static char g_logPath[MAX_PATH] = {0};
static char g_iniPath[MAX_PATH] = {0};
static char g_questsPath[MAX_PATH] = {0};

struct Config {
    bool enabled = true;
    bool debug = false;
    float iconScale = 1.0f;
    int vkToggle = VK_SCROLL, vkReload = VK_F9, vkDebug = VK_F10, vkTrace = VK_F11;
    float maxDist = 65.0f;        // world units; icons farther than this are not drawn
    bool arrow = true;            // 3D guide arrow towards the tracked objective
    float trackerX = 1.0f, trackerY = 4.0f;  // tracker panel margin multipliers (24 px at 1080p)
    int vkCycle = VK_F6, vkTracker = VK_F7;
    bool showFlagged = false;     // show markers the extractor flagged for manual review
    char questsFile[MAX_PATH] = "quests.json";
    char chainDll[MAX_PATH] = "";  // optional renamed wrapper (e.g. ReShade) to load instead of System32\opengl32.dll
};
static Config g_cfg;

static volatile LONG g_swapCount[3] = {0, 0, 0};  // wglSwapBuffers, SwapLayerBuffers, SwapMultipleBuffers
static volatile LONG g_finishTotal = 0, g_flushTotal = 0;
static unsigned long g_frame = 0;
static volatile LONG g_drawFailures = 0;
static bool g_overlayOn = true;
static bool g_keyPrev[6] = {false, false, false, false, false, false};
static double g_fps = 0.0;
static LARGE_INTEGER g_t0;           // time of the first swap
static bool g_t0Set = false;
static bool g_showAlive = true;      // large "hook alive" marker, real-time 10 s window
static LARGE_INTEGER g_qpcFreq, g_fpsStart;
static unsigned long g_fpsFrames = 0;
static int g_lastVp[4] = {0, 0, 0, 0};
static PFN_ActiveTexture g_glActiveTexture = nullptr;
static bool g_extResolved = false;
static bool g_fboWarned = false;

static void Log(const char* fmt, ...) {
    if (!g_logPath[0]) return;
    FILE* f = fopen(g_logPath, "a");
    if (!f) return;
    SYSTEMTIME st;
    GetLocalTime(&st);
    fprintf(f, "[%02d:%02d:%02d.%03d] ", st.wHour, st.wMinute, st.wSecond, st.wMilliseconds);
    va_list ap;
    va_start(ap, fmt);
    vfprintf(f, fmt, ap);
    va_end(ap);
    fputc('\n', f);
    fclose(f);
}

static void BuildPaths() {
    GetModuleFileNameA(nullptr, g_dir, MAX_PATH);  // swkotor2.exe path
    char* slash = strrchr(g_dir, '\\');
    if (slash) *slash = 0;
    _snprintf(g_logPath, MAX_PATH, "%s\\quest_markers.log", g_dir);
    _snprintf(g_iniPath, MAX_PATH, "%s\\quest_markers.ini", g_dir);
    g_logPath[MAX_PATH - 1] = 0;
    g_iniPath[MAX_PATH - 1] = 0;
}

static void LoadConfig() {
    char buf[32];
    g_cfg.enabled = GetPrivateProfileIntA("Overlay", "Enabled", 1, g_iniPath) != 0;
    g_cfg.debug = GetPrivateProfileIntA("Overlay", "DebugOverlay", 0, g_iniPath) != 0;
    GetPrivateProfileStringA("Overlay", "IconScale", "1.0", buf, sizeof buf, g_iniPath);
    g_cfg.iconScale = (float)atof(buf);
    if (!(g_cfg.iconScale >= 0.25f && g_cfg.iconScale <= 8.0f)) g_cfg.iconScale = 1.0f;
    g_cfg.vkToggle = GetPrivateProfileIntA("Hotkeys", "ToggleOverlay", VK_SCROLL, g_iniPath);
    g_cfg.vkReload = GetPrivateProfileIntA("Hotkeys", "ReloadConfig", VK_F9, g_iniPath);
    g_cfg.vkDebug = GetPrivateProfileIntA("Hotkeys", "ToggleDebug", VK_F10, g_iniPath);
    g_cfg.vkTrace = GetPrivateProfileIntA("Hotkeys", "TraceMatrices", VK_F11, g_iniPath);
    GetPrivateProfileStringA("Overlay", "MaxDrawDist", "65.0", buf, sizeof buf, g_iniPath);
    g_cfg.maxDist = (float)atof(buf);
    if (!(g_cfg.maxDist >= 5.0f && g_cfg.maxDist <= 500.0f)) g_cfg.maxDist = 65.0f;
    g_cfg.arrow = GetPrivateProfileIntA("Tracker", "GuideArrow", 1, g_iniPath) != 0;
    GetPrivateProfileStringA("Tracker", "MarginX", "1.0", buf, sizeof buf, g_iniPath);
    g_cfg.trackerX = (float)atof(buf);
    GetPrivateProfileStringA("Tracker", "MarginY", "4.0", buf, sizeof buf, g_iniPath);
    g_cfg.trackerY = (float)atof(buf);
    g_cfg.vkCycle = GetPrivateProfileIntA("Hotkeys", "CycleObjective", VK_F6, g_iniPath);
    g_cfg.vkTracker = GetPrivateProfileIntA("Hotkeys", "ToggleTracker", VK_F7, g_iniPath);
    g_cfg.showFlagged = GetPrivateProfileIntA("Overlay", "ShowFlagged", 0, g_iniPath) != 0;
    GetPrivateProfileStringA("Files", "ChainDll", "", g_cfg.chainDll, MAX_PATH, g_iniPath);
    GetPrivateProfileStringA("Files", "QuestsJson", "quests.json", g_cfg.questsFile, MAX_PATH, g_iniPath);
    if (strchr(g_cfg.questsFile, ':') || g_cfg.questsFile[0] == '\\')
        _snprintf(g_questsPath, MAX_PATH, "%s", g_cfg.questsFile);
    else
        _snprintf(g_questsPath, MAX_PATH, "%s\\%s", g_dir, g_cfg.questsFile);
    g_questsPath[MAX_PATH - 1] = 0;
    static bool firstLoad = true;
    if (firstLoad) g_overlayOn = g_cfg.enabled;  // an F9 reload must not undo a runtime overlay toggle
    firstLoad = false;
    Log("config: enabled=%d debug=%d scale=%.2f keys toggle=%d reload=%d debug=%d (%s)", g_cfg.enabled, g_cfg.debug,
        g_cfg.iconScale, g_cfg.vkToggle, g_cfg.vkReload, g_cfg.vkDebug, g_iniPath);
}

// Tries the optional ChainDll (a renamed wrapper such as ReShade's opengl32.dll) before System32.
// A chain module is accepted only if it exports the GL entry points we forward; otherwise it is
// unloaded and we fall back to the system opengl32.dll, so a bad chain file never breaks the game.
static bool ChainExportsOk(HMODULE m) {
    static const char* req[] = {"wglSwapBuffers", "wglGetProcAddress", "wglMakeCurrent", "wglCreateContext", "glGetString"};
    for (const char* n : req)
        if (!GetProcAddress(m, n)) { Log("ChainDll is missing export %s", n); return false; }
    return true;
}

static HMODULE TryLoadChain() {
    if (!g_cfg.chainDll[0]) return nullptr;
    char path[MAX_PATH];
    if (strchr(g_cfg.chainDll, ':') || g_cfg.chainDll[0] == '\\')
        _snprintf(path, MAX_PATH, "%s", g_cfg.chainDll);
    else
        _snprintf(path, MAX_PATH, "%s\\%s", g_dir, g_cfg.chainDll);
    path[MAX_PATH - 1] = 0;
    const char* base = strrchr(path, '\\');
    base = base ? base + 1 : path;
    if (_stricmp(base, "opengl32.dll") == 0) {
        Log("ChainDll '%s' would load this proxy itself; ignored", g_cfg.chainDll);
        return nullptr;
    }
    if (GetFileAttributesA(path) == INVALID_FILE_ATTRIBUTES) {
        Log("ChainDll '%s' not found; falling back to System32 opengl32.dll", path);
        return nullptr;
    }
    HMODULE m = LoadLibraryA(path);
    if (!m) { Log("ChainDll '%s' failed to load (error %lu); falling back", path, GetLastError()); return nullptr; }
    if (!ChainExportsOk(m)) { FreeLibrary(m); return nullptr; }
    Log("chain-loaded wrapper: %s", path);
    return m;
}

static bool LoadReal() {
    char sys[MAX_PATH] = {0};
    GetSystemDirectoryA(sys, MAX_PATH);
    strcat_s(sys, MAX_PATH, "\\opengl32.dll");
    // The chain wrapper (e.g. ReShade) is NOT loaded here: LoadLibrary-ing it from inside our DllMain makes its
    // own DllMain fail (error 1114, verified with ReShade 6.8). ChainThread loads it right after attach and
    // swaps the forwarded entry points over.
    g_realGL = LoadLibraryA(sys);
    if (!g_realGL) return false;

#define RESOLVE(n) p_##n = GetProcAddress(g_realGL, #n);
    FWD_LIST(RESOLVE)
    MANUAL_LIST(RESOLVE)
#undef RESOLVE
    bool manualOk = true;
#define CHECK_PTR(n) if (!p_##n) { Log("real opengl32 is missing " #n); manualOk = false; }
    MANUAL_LIST(CHECK_PTR)
#undef CHECK_PTR
    if (!manualOk) return false;
    char loadedPath[MAX_PATH] = {0};
    GetModuleFileNameA(g_realGL, loadedPath, MAX_PATH);
    Log("real opengl32 loaded: %s (swap=%p swapLayer=%p swapMulti=%p finish=%p flush=%p)", loadedPath, p_wglSwapBuffers,
        p_wglSwapLayerBuffers, p_wglSwapMultipleBuffers, p_glFinish, p_glFlush);

    // Every GL entry point the overlay uses must be present, or the overlay stays disabled.
    FARPROC need[] = {p_glGetIntegerv, p_glGetError, p_glPushAttrib, p_glPopAttrib, p_glGetFloatv, p_glLoadMatrixf,
                      p_glMatrixMode, p_glLoadIdentity, p_glOrtho, p_glEnable, p_glDisable, p_glBlendFunc,
                      p_glBegin, p_glEnd, p_glColor4f, p_glVertex2f, p_glColorMask, p_glPolygonMode};
    for (FARPROC f : need)
        if (!f) { Log("a required GL entry point is missing; overlay drawing disabled"); return false; }
    return p_wglSwapBuffers && p_wglSwapLayerBuffers && p_wglSwapMultipleBuffers && p_glFinish && p_glFlush;
}

// Runs on its own thread, started from DllMain, so the chain DLL initialises outside the loader lock.
// Every forwarded/hand-written entry point the chain also exports is re-pointed at it (aligned 32-bit
// stores, atomic on x86). Names the chain lacks keep pointing at the system opengl32.dll. If the chain
// cannot be loaded or lacks the core exports, nothing changes and the game runs on the system OpenGL.
static DWORD WINAPI ChainThread(LPVOID) {
    HMODULE m = TryLoadChain();
    if (!m) return 0;
    int swapped = 0, kept = 0;
#define SWAP_PTR(n) { FARPROC f = GetProcAddress(m, #n); if (f) { p_##n = f; ++swapped; } else { ++kept; } }
    FWD_LIST(SWAP_PTR)
    MANUAL_LIST(SWAP_PTR)
#undef SWAP_PTR
    g_realGL = m;
    char loadedPath[MAX_PATH] = {0};
    GetModuleFileNameA(m, loadedPath, MAX_PATH);
    Log("chain active: %s (%d entry points re-pointed, %d kept on system opengl32; swap=%p)", loadedPath, swapped, kept,
        p_wglSwapBuffers);
    return 0;
}

// ---- Camera tracking: observes the game's own matrix calls, never changes them ----
// P = the last perspective projection the game made current. V = the modelview matrix at the first
// glPushMatrix of a frame after a perspective projection became current and the modelview is not identity
// (heuristic: engines set the camera view, then push/pop per object). Verified empirically with the F11 trace.
static unsigned g_mode = GL_MODELVIEW;  // matrix mode as the game last set it (kept in step with attrib push/pop)
struct AttribSave { bool transform; unsigned mode; };
static AttribSave g_attribStack[64];
static int g_attribDepth = 0;
static float g_P[16], g_V[16], g_VP[16];
static bool g_projIsPersp = false, g_havePersp = false, g_vCaptured = false;
static bool g_camValid = false;           // snapshot for this frame's overlay pass
static float g_camP[16], g_camV[16];
static volatile LONG g_perspCaptures = 0, g_vCaptures = 0;
static FILE* g_traceFile = nullptr;       // F11: trace one whole frame of matrix calls
static int g_traceLines = 0;
static bool g_traceArmed = false, g_tracing = false;
static char g_tracePath[MAX_PATH] = {0};

static void Tr(const char* fmt, ...) {
    if (!g_traceFile || g_traceLines >= 6000) return;
    va_list ap;
    va_start(ap, fmt);
    vfprintf(g_traceFile, fmt, ap);
    va_end(ap);
    fputc('\n', g_traceFile);
    ++g_traceLines;
}
#define TRACE(...) do { if (g_tracing) Tr(__VA_ARGS__); } while (0)

static const char* ModeName(unsigned m) { return m == GL_MODELVIEW ? "MV" : m == GL_PROJECTION ? "PROJ" : m == 0x1702 ? "TEX" : "?"; }

static void TrMat(const char* name, const float* m) {
    if (!g_tracing || !m) return;
    Tr("[%s] %s  %.4f %.4f %.4f %.4f | %.4f %.4f %.4f %.4f | %.4f %.4f %.4f %.4f | %.4f %.4f %.4f %.4f", ModeName(g_mode), name,
       m[0], m[1], m[2], m[3], m[4], m[5], m[6], m[7], m[8], m[9], m[10], m[11], m[12], m[13], m[14], m[15]);
}
static void TrMatD(const char* name, const double* m) {
    if (!g_tracing || !m) return;
    float f[16];
    for (int i = 0; i < 16; ++i) f[i] = (float)m[i];
    TrMat(name, f);
}

static bool IsIdentity(const float* m) {
    for (int i = 0; i < 16; ++i)
        if (fabsf(m[i] - ((i % 5 == 0) ? 1.0f : 0.0f)) > 1e-4f) return false;
    return true;
}

// Re-read the projection matrix after the game modified it and classify it.
static void CheckProjection() {
    float m[16];
    GL_(GetFloatv, glGetFloatv)(GL_PROJECTION_MATRIX, m);
    bool persp = fabsf(m[11] + 1.0f) < 1e-3f && fabsf(m[15]) < 1e-3f && m[0] > 0.0f && m[5] > 0.0f;
    g_projIsPersp = persp;
    if (persp) {
        memcpy(g_P, m, sizeof m);
        g_havePersp = true;
        InterlockedIncrement(&g_perspCaptures);
        TRACE("  -> perspective projection captured: fovY=%.2f aspect=%.3f", 2.0f * atanf(1.0f / m[5]) * 57.29578f, m[5] / m[0]);
    }
}

// World -> screen using the frame's snapshot. Screen origin is top-left (matches the overlay's ortho).
static bool WorldToScreen(float x, float y, float z, int w, int h, float* sx, float* sy) {
    const float* V = g_camV;
    const float* P = g_camP;
    float vx = V[0] * x + V[4] * y + V[8] * z + V[12];
    float vy = V[1] * x + V[5] * y + V[9] * z + V[13];
    float vz = V[2] * x + V[6] * y + V[10] * z + V[14];
    float vw = V[3] * x + V[7] * y + V[11] * z + V[15];
    float cx = P[0] * vx + P[4] * vy + P[8] * vz + P[12] * vw;
    float cy = P[1] * vx + P[5] * vy + P[9] * vz + P[13] * vw;
    float cw = P[3] * vx + P[7] * vy + P[11] * vz + P[15] * vw;
    if (cw <= 1e-4f) return false;  // behind the camera
    *sx = (cx / cw * 0.5f + 0.5f) * (float)w;
    *sy = (1.0f - (cy / cw * 0.5f + 0.5f)) * (float)h;
    return true;
}

// Camera eye in world space from a pure view matrix: eye = -R^T * t.
static void CamEye(float* e) {
    const float* V = g_camV;
    for (int i = 0; i < 3; ++i) e[i] = -(V[i * 4 + 0] * V[12] + V[i * 4 + 1] * V[13] + V[i * 4 + 2] * V[14]);
}

// ---- Read-only game object scanner (addresses: OFFSETS.md; non-ASLR, absolute VAs) ----
// Everything here only READS game memory, inside SEH, with bounded loops. Disabled unless the exe's code
// at the anchor addresses matches the verified Steam build.
#define MAX_OBJS 2048
struct ObjInfo { char tag[40]; float pos[3]; float head; unsigned char type; bool isPC; unsigned id; int hp; };
static bool g_anyAliveHp = false;  // some creature reports hp > 0: the hp field looks sane, so hp <= 0 can mean dead
static bool g_objTruncated = false;
static bool g_uiMenu = false, g_uiConv = false;  // a full-screen menu is open / a conversation is running
static ObjInfo g_objs[MAX_OBJS];
static int g_objCount = 0;
static char g_modName[20] = {0};
static int g_scanState = 0;          // 0 not run, 1 ok, <0 failure step
static bool g_objVerified = false, g_objUsable = false;
static float g_pcPos[3] = {0, 0, 0};
static bool g_havePC = false;

#define RD32(a) (*(volatile unsigned*)(a))
#define RD8(a) (*(volatile unsigned char*)(a))
#define RDF(a) (*(volatile float*)(a))

static bool VerifyBuild() {
    static const unsigned char sigA[] = {0x55, 0x8B, 0xEC, 0x83, 0xEC, 0x24, 0x89, 0x4D, 0xDC, 0xA1};
    static const unsigned char sigB[] = {0x55, 0x8B, 0xEC, 0x83, 0xEC, 0x18, 0x89, 0x4D, 0xE8, 0x8B, 0x45, 0x08, 0x25, 0xFF, 0xFF, 0xFF, 0x7F};
    bool ok = false;
    __try {
        ok = GetModuleHandleA(NULL) == (HMODULE)0x400000 && memcmp((void*)0x522AF0, sigA, sizeof sigA) == 0 &&
             RD32(0x522AF0 + 10) == 0xA1B4A4 && memcmp((void*)0x53DFB0, sigB, sizeof sigB) == 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) { ok = false; }
    return ok;
}

static unsigned LookupObj(unsigned arr, unsigned id) {
    unsigned buckets = RD32(arr);
    if (!buckets) return 0;
    unsigned n = RD32(buckets + ((id & 0xFFF) + ((id >> 31) << 12)) * 4);
    for (int guard = 0; n && guard < 64; ++guard) {
        if (RD32(n) == (id & 0x7FFFFFFF)) return RD32(n + 4);
        n = RD32(n + 8);
    }
    return 0;
}

// Plain-C scan (no C++ objects with destructors in this frame, so __try is legal).
static void ScanObjectsImpl() {
    g_objCount = 0;
    g_havePC = false;
    unsigned g = RD32(0xA1B4A4);
    if (!g) { g_scanState = -1; return; }
    // module name: CSWCModule = [[[g+4]+4]+0x18], CExoString at +0x38
    unsigned cli = RD32(g + 4);
    unsigned cliInt = cli ? RD32(cli + 4) : 0;
    unsigned cmod = cliInt ? RD32(cliInt + 0x18) : 0;
    unsigned gui = cliInt ? RD32(cliInt + 0x40) : 0;
    g_uiMenu = gui && RD32(gui + 0x30) != 0;
    g_uiConv = gui && RD32(gui + 0xCC) != 0;
    g_modName[0] = 0;
    if (cmod) {
        unsigned s = RD32(cmod + 0x38), len = RD32(cmod + 0x3C);
        if (s && len > 1 && len < 20) { memcpy(g_modName, (void*)s, len - 1); g_modName[len - 1] = 0; }
    }
    unsigned srv = RD32(g + 8);
    unsigned si = srv ? RD32(srv + 4) : 0;
    if (!si) { g_scanState = -2; return; }
    unsigned modid = RD32(si + 0x10060);
    if (modid == 0x7F000000) { g_scanState = -3; return; }
    unsigned arr = RD32(si + 0x1005C);
    if (!arr) { g_scanState = -4; return; }
    unsigned mp = LookupObj(arr, modid);
    if (!mp) { g_scanState = -5; return; }
    unsigned mod = mp - 0x1C;
    unsigned areaid = RD32(mod + 0x40);
    unsigned ap = LookupObj(arr, areaid);
    if (!ap || RD8(ap + 8) != 4) { g_scanState = -6; return; }
    unsigned area = ap - 0x120;
    unsigned list = RD32(area + 0x194);
    int n = (int)RD32(area + 0x198);
    if (!list || n < 0 || n > 0x4000) { g_scanState = -7; return; }
    g_anyAliveHp = false;
    g_objTruncated = false;
    for (int i = 0; i < n; ++i) {
        if (g_objCount >= MAX_OBJS) { g_objTruncated = true; break; }
        unsigned id = RD32(list + (unsigned)i * 4);
        unsigned p = LookupObj(arr, id);
        if (!p || RD32(p + 4) != id) continue;
        unsigned char t = RD8(p + 8);
        if (t != 5 && t != 7 && t != 9 && t != 10 && t != 12) continue;
        ObjInfo& o = g_objs[g_objCount];
        o.type = t;
        o.id = id;
        o.tag[0] = 0;
        unsigned s = RD32(p + 0x18), len = RD32(p + 0x1C);
        if (s && len > 1 && len < 64) {
            unsigned c = len - 1 > 39 ? 39 : len - 1;
            memcpy(o.tag, (void*)s, c);
            o.tag[c] = 0;
        }
        o.pos[0] = RDF(p + 0x94); o.pos[1] = RDF(p + 0x98); o.pos[2] = RDF(p + 0x9C);
        o.head = 1.8f;
        o.isPC = false;
        o.hp = (int)RD32(p + 0xE0);
        if (t == 5) {
            unsigned st = RD32(p + 0x1198);
            if (st) o.isPC = RD32(st + 0x6C) != 0;
            unsigned dim = RD32(p + 0x380);
            if (dim) { float hh = RDF(dim + 0x14); if (hh > 0.2f && hh < 6.0f) o.head = hh; }
            if (o.hp > 0 && o.hp < 100000) g_anyAliveHp = true;
        }
        if (o.isPC) { memcpy(g_pcPos, o.pos, sizeof g_pcPos); g_havePC = true; }
        ++g_objCount;
    }
    g_scanState = 1;
}

static void ScanObjects() {
    if (!g_objVerified) {
        g_objVerified = true;
        g_objUsable = VerifyBuild();
        Log("object scanner: build verification %s", g_objUsable ? "PASSED (Steam build signatures match)" : "FAILED (scanner disabled)");
    }
    if (!g_objUsable) return;
    // Transient faults are expected while an area/module is being torn down; only give up after a long
    // unbroken run of failing frames.
    static int consecFaults = 0;
    if (consecFaults >= 300) return;
    __try { ScanObjectsImpl(); consecFaults = 0; }
    __except (EXCEPTION_EXECUTE_HANDLER) {
        g_scanState = -99;
        g_objCount = 0;
        g_modName[0] = 0;
        g_uiMenu = g_uiConv = false;
        if (++consecFaults == 1) Log("object scanner: access fault (scan aborted, will retry)");
        if (consecFaults == 300) Log("object scanner: 300 consecutive faulting frames, scanner disabled");
    }
    if (g_objTruncated) {
        static bool warned = false;
        if (!warned) { warned = true; Log("object scanner: area has more than %d objects, extra ones ignored", MAX_OBJS); }
    }
    static int lastState = 12345;
    static char lastMod[20] = {0};
    if (g_scanState != lastState || strcmp(lastMod, g_modName) != 0) {
        lastState = g_scanState;
        memcpy(lastMod, g_modName, sizeof lastMod);
        Log("object scanner: module='%s' state=%d objects=%d pc=%d (%.1f %.1f %.1f)", g_modName, g_scanState, g_objCount,
            g_havePC ? 1 : 0, g_pcPos[0], g_pcPos[1], g_pcPos[2]);
    }
}

#include "quest_engine.inc"

// ---- Drawing helpers (immediate mode, valid only inside the guarded draw pass) ----
static inline void V(float x, float y) { GL_(Vertex2f, glVertex2f)(x, y); }
static inline void Quad(float x0, float y0, float x1, float y1) { V(x0, y0); V(x1, y0); V(x1, y1); V(x0, y1); }
static inline void Col(float r, float g, float b, float a) { GL_(Color4f, glColor4f)(r, g, b, a); }

// Diamond (rotated square) as a quad.
static void Diamond(float cx, float cy, float s) { V(cx, cy - s); V(cx + s, cy); V(cx, cy + s); V(cx - s, cy); }

// Text as horizontal pixel runs; px = on-screen size of one font pixel (use integers for crispness).
static float TextWidth(const char* s, float px) { return (float)strlen(s) * 6.0f * px; }
static void Text(float x, float y, float px, const char* s) {
    for (; *s; ++s, x += 6.0f * px) {
        const Glyph* g = FindGlyph(*s);
        if (!g) continue;
        for (int r = 0; r < 7; ++r) {
            unsigned char bits = g->rows[r];
            int c = 0;
            while (c < 5) {
                if (bits & (0x10 >> c)) {
                    int c0 = c;
                    while (c < 5 && (bits & (0x10 >> c))) ++c;
                    Quad(x + c0 * px, y + r * px, x + c * px, y + (r + 1) * px);
                } else {
                    ++c;
                }
            }
        }
    }
}

// Quest icon: dark outline diamond, coloured diamond, dark glyph on top. Centre (cx,cy), half-size s.
static void QuestIcon(float cx, float cy, float s, float r, float g, float b, char glyph) {
    float px = floorf(s / 6.0f);
    if (px < 1.0f) px = 1.0f;
    float ol = floorf(s / 8.0f);
    if (ol < 1.0f) ol = 1.0f;
    GL_(Begin, glBegin)(GL_QUADS);
    Col(0.0f, 0.0f, 0.0f, 0.85f);
    Diamond(cx, cy, s + ol);
    Col(r, g, b, 1.0f);
    Diamond(cx, cy, s);
    Col(0.08f, 0.05f, 0.0f, 1.0f);
    char t[2] = {glyph, 0};
    Text(floorf(cx - 2.5f * px), floorf(cy - 3.5f * px), px, t);
    GL_(End, glEnd)();
}

static void DebugBanner(int w, int h) {
    float px = floorf((float)h / 540.0f);
    if (px < 2.0f) px = 2.0f;
    char l[12][96];
    int n = 0;
    _snprintf(l[n++], sizeof l[0], "KQM MILESTONE B2  [SCRLK TOGGLE] [F10 DEBUG] [F11 TRACE]");
    _snprintf(l[n++], sizeof l[0], "FPS: %.1f  FRAME: %lu", g_fps, g_frame);
    _snprintf(l[n++], sizeof l[0], "VIEWPORT: %dX%d", w, h);
    _snprintf(l[n++], sizeof l[0], "SWAP: %ld  FINISH: %ld", (long)g_swapCount[0], (long)g_finishTotal);
    if (g_camValid) {
        float e[3];
        CamEye(e);
        _snprintf(l[n++], sizeof l[0], "CAM OK  FOVY: %.1f  ASPECT: %.3f", 2.0f * atanf(1.0f / g_camP[5]) * 57.29578f,
                  g_camP[5] / g_camP[0]);
        _snprintf(l[n++], sizeof l[0], "EYE: %.2f %.2f %.2f", e[0], e[1], e[2]);
    } else {
        _snprintf(l[n++], sizeof l[0], "CAM NONE  PERSP SEEN: %d  V THIS FRAME: %d", g_havePersp ? 1 : 0, g_vCaptured ? 1 : 0);
    }
    _snprintf(l[n++], sizeof l[0], "CAPTURES  PERSP: %ld  V: %ld", (long)g_perspCaptures, (long)g_vCaptures);
    _snprintf(l[n++], sizeof l[0], "MODULE: %s  SCAN: %d  OBJECTS: %d", g_modName[0] ? g_modName : "?", g_scanState, g_objCount);
    if (g_havePC)
        _snprintf(l[n++], sizeof l[0], "PC: %.1f %.1f %.1f", g_pcPos[0], g_pcPos[1], g_pcPos[2]);
    else
        _snprintf(l[n++], sizeof l[0], "PC: NOT FOUND  SCANNER %s", g_objUsable ? "ON" : "OFF");
    _snprintf(l[n++], sizeof l[0], "QUESTS: %d MARKERS/%d MODULES  HERE: %d  SHOWN: %d  ICONS: %d", g_dbMarkers, g_dbModules,
              g_moduleMarkers, g_shownMarkers, g_iconCount);
    _snprintf(l[n++], sizeof l[0], "JOURNAL: %d  MENU: %d  CONV: %d  FLAGGED: %s", g_jrCount, g_uiMenu ? 1 : 0, g_uiConv ? 1 : 0,
              g_cfg.showFlagged ? "SHOWN" : "HIDDEN");
    float maxw = 0;
    for (int i = 0; i < n; ++i) {
        l[i][95] = 0;
        float tw = TextWidth(l[i], px);
        if (tw > maxw) maxw = tw;
    }
    float x = 8.0f * px, y = 8.0f * px, pad = 3.0f * px, lh = 9.0f * px;
    GL_(Begin, glBegin)(GL_QUADS);
    Col(0.0f, 0.0f, 0.0f, 0.65f);
    Quad(x - pad, y - pad, x + maxw + pad, y + (float)n * lh + pad - 2.0f * px);
    Col(1.0f, 1.0f, 1.0f, 1.0f);
    for (int i = 0; i < n; ++i) Text(x, y + i * lh, px, l[i]);
    GL_(End, glEnd)();
}

// Debug self-test of the captured camera: three world points in front of the eye must land at the screen
// centre (green), to its right (blue) and above it (magenta). Proves P*V math and the matrix conventions.
static void CameraSelfTest(int w, int h, float k) {
    if (!g_camValid) return;
    float e[3];
    CamEye(e);
    const float* V = g_camV;
    float f[3] = {-V[2], -V[6], -V[10]};  // world-space forward
    float r[3] = {V[0], V[4], V[8]};      // world-space right
    float u[3] = {V[1], V[5], V[9]};      // world-space up
    float pts[3][3];
    for (int i = 0; i < 3; ++i) {
        float c = e[i] + f[i] * 10.0f;
        pts[0][i] = c;
        pts[1][i] = c + r[i] * 3.0f;
        pts[2][i] = c + u[i] * 2.0f;
    }
    const float cols[3][3] = {{0.1f, 1.0f, 0.1f}, {0.2f, 0.5f, 1.0f}, {1.0f, 0.2f, 1.0f}};
    float s = floorf(10.0f * k);
    float t = floorf(2.0f * k) < 1.0f ? 1.0f : floorf(2.0f * k);
    GL_(Begin, glBegin)(GL_QUADS);
    for (int i = 0; i < 3; ++i) {
        float sx, sy;
        if (!WorldToScreen(pts[i][0], pts[i][1], pts[i][2], w, h, &sx, &sy)) continue;
        sx = floorf(sx);
        sy = floorf(sy);
        Col(cols[i][0], cols[i][1], cols[i][2], 1.0f);
        Quad(sx - s, sy - t, sx + s, sy + t);
        Quad(sx - t, sy - s, sx + t, sy + s);
    }
    GL_(End, glEnd)();
}

// Debug labels: every creature/placeable/door/waypoint near the camera gets a tag label above its head.
// Proves the object list, positions and the projection against what is visible on screen.
static void DrawObjectLabels(int w, int h, float k) {
    if (!g_camValid || g_objCount <= 0) return;
    float e[3];
    CamEye(e);
    float px = floorf(1.5f * k);
    if (px < 1.0f) px = 1.0f;
    const float maxd2 = 35.0f * 35.0f;
    GL_(Begin, glBegin)(GL_QUADS);
    for (int i = 0; i < g_objCount; ++i) {
        const ObjInfo& o = g_objs[i];
        if (o.isPC) continue;
        float dx = o.pos[0] - e[0], dy = o.pos[1] - e[1], dz = o.pos[2] - e[2];
        if (dx * dx + dy * dy + dz * dz > maxd2) continue;
        float zoff = (o.type == 5) ? o.head + 0.3f : 0.6f;
        float sx, sy;
        if (!WorldToScreen(o.pos[0], o.pos[1], o.pos[2] + zoff, w, h, &sx, &sy)) continue;
        if (sx < 0 || sy < 0 || sx > (float)w || sy > (float)h) continue;
        char t[32];
        _snprintf(t, sizeof t, "%s%s%d", o.tag[0] ? o.tag : "?", o.type == 5 ? " HP" : " ", o.type == 5 ? o.hp : 0);
        t[31] = 0;
        for (char* c = t; *c; ++c) if (*c == '_') *c = '-';
        float tw = TextWidth(t, px);
        float x = floorf(sx - tw * 0.5f), y = floorf(sy - 9.0f * px);
        float r = 0.2f, g = 1.0f, b = 0.4f;  // creatures green
        if (o.type == 9) { r = 0.4f; g = 0.7f; b = 1.0f; }       // placeables blue
        else if (o.type == 10) { r = 1.0f; g = 0.6f; b = 0.2f; }  // doors orange
        else if (o.type == 12 || o.type == 7) { r = 1.0f; g = 0.3f; b = 1.0f; }  // waypoints/triggers magenta
        Col(0.0f, 0.0f, 0.0f, 0.6f);
        Quad(x - px, y - px, x + tw + px, y + 8.0f * px);
        Col(r, g, b, 1.0f);
        Text(x, y, px, t);
        Col(r, g, b, 1.0f);
        Diamond(floorf(sx), floorf(sy), 2.0f * px);
    }
    GL_(End, glEnd)();
}

#include "ui_draw.inc"

// Quest icons above the heads of the objects EvalQuests() selected. The icon floats a clear gap above the head.
static void DrawQuestIcons(int w, int h, float k) {
    if (!g_camValid) return;
    float e[3];
    CamEye(e);
    const float maxd = g_cfg.maxDist;
    const float t = NowSec();
    for (int i = 0; i < g_iconCount; ++i) {
        const ObjInfo& o = g_objs[g_icons[i].obj];
        float dx = o.pos[0] - e[0], dy = o.pos[1] - e[1], dz = o.pos[2] - e[2];
        float d = sqrtf(dx * dx + dy * dy + dz * dz);
        bool isTracked = (g_tracked >= 0 && g_rows[g_tracked].obj == g_icons[i].obj);
        if (d > maxd && !isTracked) continue;  // the tracked objective is shown at any range
        float zoff = (o.type == 5) ? o.head + 0.80f : 1.6f;
        float sx, sy;
        if (!WorldToScreen(o.pos[0], o.pos[1], o.pos[2] + zoff, w, h, &sx, &sy)) continue;
        float near01 = 1.0f - d / maxd;
        if (near01 < 0.0f) near01 = 0.0f;
        float s = floorf(k * (14.0f + 9.0f * near01));  // nearer = larger
        float bob = sinf(t * 2.4f + (float)i) * 0.10f * s;
        float cy = sy - (2.1f * s + 10.0f * k) - bob;
        if (sx < -2 * s || cy < -2 * s || sx > (float)w + 2 * s || cy > (float)h + 2 * s) continue;
        float pulse = 0.75f + 0.25f * sinf(t * 3.1f + (float)i);
        KotorIcon(floorf(sx), floorf(cy), s, g_icons[i].icon, pulse, true);
    }
    // an exit the tracked quest routes through (not a quest object, so it has no icon of its own)
    if (g_tracked >= 0 && g_rows[g_tracked].route) {
        const ObjInfo& o = g_objs[g_rows[g_tracked].target];
        float sx, sy;
        float zoff = (o.type == 10) ? 1.6f : 1.2f;
        if (WorldToScreen(o.pos[0], o.pos[1], o.pos[2] + zoff, w, h, &sx, &sy)) {
            float s = floorf(k * 16.0f);
            KotorIcon(floorf(sx), floorf(sy - (2.1f * s + 10.0f * k)), s, '?', 0.75f + 0.25f * sinf(t * 3.0f), true);
        }
    }
}

static void UpdateClickScale(int vpW, int vpH);

// The real overlay pass. Must be called with a current GL context at swap time.
static void DrawOverlayImpl() {
    int vp[4] = {0, 0, 0, 0};
    GL_(GetIntegerv, glGetIntegerv)(GL_VIEWPORT, vp);
    int w = vp[2], h = vp[3];
    if (w <= 0 || h <= 0) {
        static bool logged = false;
        if (!logged) { Log("draw skipped: viewport is %dx%d", w, h); logged = true; }
        return;
    }
    memcpy(g_lastVp, vp, sizeof vp);

    // Drawing must go to the default framebuffer that SwapBuffers presents.
    int fbo = 0;
    GL_(GetIntegerv, glGetIntegerv)(GL_FRAMEBUFFER_BINDING, &fbo);
    GL_(GetError, glGetError)();  // clear the error raised if FBOs are unsupported
    if (fbo != 0) {
        if (!g_fboWarned) { Log("draw skipped: framebuffer object %d is bound at swap time", fbo); g_fboWarned = true; }
        return;
    }

    if (!g_extResolved) {
        g_extResolved = true;
        PFN_GetProcAddress gpa = (PFN_GetProcAddress)p_wglGetProcAddress;
        if (gpa) {
            g_glActiveTexture = (PFN_ActiveTexture)gpa("glActiveTexture");
            if (!g_glActiveTexture) g_glActiveTexture = (PFN_ActiveTexture)gpa("glActiveTextureARB");
        }
        GL_(GetError, glGetError)();
        Log("glActiveTexture=%p", g_glActiveTexture);
    }

    int activeTex = GL_TEXTURE0;
    if (g_glActiveTexture) GL_(GetIntegerv, glGetIntegerv)(GL_ACTIVE_TEXTURE, &activeTex);

    // Save everything we touch. PushAttrib covers enables, viewport, colour, blend, polygon, texture state.
    // Matrices are saved by value (glGetFloatv) and restored with glLoadMatrixf instead of using the matrix
    // stacks: no stack-depth limits, and no dependence on which matrix mode the game left current.
    float projSave[16], mvSave[16];
    GL_(GetFloatv, glGetFloatv)(GL_PROJECTION_MATRIX, projSave);
    GL_(GetFloatv, glGetFloatv)(GL_MODELVIEW_MATRIX, mvSave);
    GL_(PushAttrib, glPushAttrib)(GL_ALL_ATTRIB_BITS);  // also saves/restores the current matrix mode
    GL_(MatrixMode, glMatrixMode)(GL_PROJECTION);
    ((PFN_v)p_glLoadIdentity)();
    GL_(Ortho, glOrtho)(0.0, (double)w, (double)h, 0.0, -1.0, 1.0);
    GL_(MatrixMode, glMatrixMode)(GL_MODELVIEW);
    ((PFN_v)p_glLoadIdentity)();

    if (g_glActiveTexture) {
        for (unsigned u = 0; u < 4; ++u) {
            g_glActiveTexture(GL_TEXTURE0 + u);
            GL_(Enable, glDisable)(GL_TEXTURE_2D);
        }
        g_glActiveTexture(GL_TEXTURE0);
    } else {
        GL_(Enable, glDisable)(GL_TEXTURE_2D);
    }
    GL_(Enable, glDisable)(GL_DEPTH_TEST);
    GL_(Enable, glDisable)(GL_LIGHTING);
    GL_(Enable, glDisable)(GL_CULL_FACE);
    GL_(Enable, glDisable)(GL_FOG);
    GL_(Enable, glDisable)(GL_ALPHA_TEST);
    GL_(Enable, glDisable)(GL_SCISSOR_TEST);
    GL_(Enable, glDisable)(GL_STENCIL_TEST);
    GL_(Enable, glDisable)(GL_DITHER);
    GL_(Enable, glDisable)(GL_COLOR_LOGIC_OP);
    for (unsigned c = 0; c < 6; ++c) GL_(Enable, glDisable)(GL_CLIP_PLANE0 + c);
    GL_(ColorMask, glColorMask)(1, 1, 1, 1);
    GL_(PolygonMode, glPolygonMode)(GL_FRONT_AND_BACK, GL_FILL);
    GL_(Enable, glEnable)(GL_BLEND);
    GL_(BlendFunc, glBlendFunc)(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);

    UpdateClickScale(w, h);
    float k = ((float)h / 1080.0f) * g_cfg.iconScale;
    if (k < 0.5f) k = 0.5f;

    DrawQuestIcons(w, h, k);
    DrawTracker(w, h, k);
    DrawCompass(w, h, k);

    if (g_cfg.debug) {
        DebugBanner(w, h);
        CameraSelfTest(w, h, k);
        DrawObjectLabels(w, h, k);
    }

    // Restore.
    GL_(MatrixMode, glMatrixMode)(GL_PROJECTION);
    GL_(LoadMatrixf, glLoadMatrixf)(projSave);
    GL_(MatrixMode, glMatrixMode)(GL_MODELVIEW);
    GL_(LoadMatrixf, glLoadMatrixf)(mvSave);
    ((PFN_v)p_glPopAttrib)();  // restores attributes and the game's original matrix mode
    if (g_glActiveTexture) g_glActiveTexture((unsigned)activeTex);
    GL_(GetError, glGetError)();  // never leak an error we caused
}

static bool DrawOverlaySafe() {
    __try {
        DrawOverlayImpl();
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        InterlockedExchange(&g_drawFailures, 3);  // no safe cleanup after a fault: stop drawing immediately
        return false;
    }
}

static bool GameFocused() {
    HWND h = GetForegroundWindow();
    if (!h) return false;
    DWORD pid = 0;
    GetWindowThreadProcessId(h, &pid);
    return pid == GetCurrentProcessId();
}

// ---- Mouse clicks on the tracker panel ----
// The panel's rows are clickable. To keep such a click from also reaching the game (it would walk the character),
// the game window procedure is wrapped: only left clicks that land on a registered panel rectangle are consumed;
// every other message is forwarded untouched. No game code or data is modified.
static WNDPROC g_oldWndProc = nullptr;
static HWND g_gameWnd = nullptr;
static bool g_wndUnicode = false;
static bool g_eatUp = false;
static float g_clickSx = 1.0f, g_clickSy = 1.0f;  // window client pixels -> viewport pixels

static LRESULT CALLBACK KqWndProc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    if (msg == WM_KILLFOCUS || msg == WM_CANCELMODE || msg == WM_CAPTURECHANGED || (msg == WM_ACTIVATE && LOWORD(wp) == WA_INACTIVE)) g_eatUp = false;
    if (msg == WM_LBUTTONDOWN || msg == WM_LBUTTONDBLCLK || msg == WM_LBUTTONUP) {
        if (msg != WM_LBUTTONUP) {
            g_eatUp = false;
            float fx = (float)(short)LOWORD(lp) * g_clickSx, fy = (float)(short)HIWORD(lp) * g_clickSy;
            for (int i = 0; i < g_hitN; ++i) {
                const Hit& hh = g_hits[i];
                if (fx >= hh.x0 && fx <= hh.x1 && fy >= hh.y0 && fy <= hh.y1) {
                    g_clickIdx = hh.idx;
                    strncpy(g_clickPlot, hh.plot, 39); g_clickPlot[39] = 0;
                    InterlockedExchange(&g_clickAct, hh.act);
                    g_eatUp = true;
                    return 0;
                }
            }
        } else if (g_eatUp) {
            g_eatUp = false;
            return 0;
        }
    }
    return g_wndUnicode ? CallWindowProcW(g_oldWndProc, hwnd, msg, wp, lp) : CallWindowProcA(g_oldWndProc, hwnd, msg, wp, lp);
}

typedef HDC (WINAPI *PFN_GetCurrentDC)(void);
static void InstallClickHook() {
    // the window we draw into (the GL context's window), re-checked every frame in case the game recreates it
    PFN_GetCurrentDC gcd = (PFN_GetCurrentDC)p_wglGetCurrentDC;
    if (!gcd) return;
    HDC dc = gcd();
    HWND hw = dc ? WindowFromDC(dc) : nullptr;
    if (!hw || hw == g_gameWnd) return;
    if (g_gameWnd && IsWindow(g_gameWnd)) return;  // already wrapped one live window; never chain two
    DWORD wpid = 0;
    GetWindowThreadProcessId(hw, &wpid);
    if (wpid != GetCurrentProcessId()) return;
    g_wndUnicode = IsWindowUnicode(hw) != 0;
    WNDPROC old = (WNDPROC)(g_wndUnicode ? GetWindowLongW(hw, GWL_WNDPROC) : GetWindowLongA(hw, GWL_WNDPROC));
    if (!old) return;
    g_oldWndProc = old;
    g_gameWnd = hw;
    if (g_wndUnicode) SetWindowLongW(hw, GWL_WNDPROC, (LONG)(LONG_PTR)KqWndProc);
    else SetWindowLongA(hw, GWL_WNDPROC, (LONG)(LONG_PTR)KqWndProc);
    Log("click hook installed on window %p (unicode=%d)", (void*)hw, g_wndUnicode ? 1 : 0);
}

static void UpdateClickScale(int vpW, int vpH) {
    if (!g_gameWnd) return;
    RECT rc;
    if (GetClientRect(g_gameWnd, &rc) && rc.right > 0 && rc.bottom > 0) {
        g_clickSx = (float)vpW / (float)rc.right;
        g_clickSy = (float)vpH / (float)rc.bottom;
    }
}

static void HandleHotkeys() {
    if (!GameFocused()) return;
    const int keys[6] = {g_cfg.vkToggle, g_cfg.vkReload, g_cfg.vkDebug, g_cfg.vkTrace, g_cfg.vkCycle, g_cfg.vkTracker};
    bool now[6];
    for (int i = 0; i < 6; ++i) now[i] = keys[i] > 0 && (GetAsyncKeyState(keys[i]) & 0x8000) != 0;
    if (now[0] && !g_keyPrev[0]) { g_overlayOn = !g_overlayOn; Log("hotkey toggle: overlay=%d", g_overlayOn); }
    if (now[1] && !g_keyPrev[1]) { LoadConfig(); StartQuestLoad(); Log("hotkey reload: config and quests reloading"); }
    if (now[2] && !g_keyPrev[2]) { g_cfg.debug = !g_cfg.debug; Log("hotkey debug: debug=%d", g_cfg.debug); }
    if (now[3] && !g_keyPrev[3]) { g_traceArmed = true; Log("hotkey trace: next frame's matrix calls will be traced"); }
    if (now[4] && !g_keyPrev[4]) g_cycleReq = true;
    if (now[5] && !g_keyPrev[5]) { g_trackerOn = !g_trackerOn; Log("hotkey tracker: %d", g_trackerOn); }
    for (int i = 0; i < 6; ++i) g_keyPrev[i] = now[i];
}

// Called at the end of every frame, from inside the swap export, before the real swap.
static void OnSwap(int src) {
    InterlockedIncrement(&g_swapCount[src]);
    if (!g_ready) return;
    ++g_frame;

    // F11 trace: records every matrix call of exactly one whole frame (swap to swap).
    if (g_tracing) {
        g_tracing = false;
        if (g_traceFile) { fclose(g_traceFile); g_traceFile = nullptr; }
        Log("matrix trace written: %d lines -> %s", g_traceLines, g_tracePath);
    } else if (g_traceArmed) {
        g_traceArmed = false;
        _snprintf(g_tracePath, MAX_PATH, "%s\\quest_markers_trace.txt", g_dir);
        g_tracePath[MAX_PATH - 1] = 0;
        g_traceFile = fopen(g_tracePath, "w");
        g_traceLines = 0;
        if (g_traceFile) {
            g_tracing = true;
            Tr("# one frame of matrix calls (frame %lu). Mode tags: MV=modelview PROJ=projection TEX=texture", g_frame);
        }
    }

    // Snapshot the camera captured during the frame that is ending; reset the per-frame view capture.
    g_camValid = g_havePersp && g_vCaptured;
    if (g_camValid) {
        memcpy(g_camP, g_VP, sizeof g_VP);
        memcpy(g_camV, g_V, sizeof g_V);
    }
    g_vCaptured = false;

    // Read-only game state for this frame: area objects, journal, globals; then decide which icons to show.
    if (g_overlayOn) {
        ScanObjects();
        ReadState((g_frame % 30) == 0);
        EvalQuests();
        BuildRows();
    } else {
        g_iconCount = 0;
        g_rowCount = 0;
        g_hitN = 0;
    }

    // fps over ~1 s windows
    if (g_fpsFrames == 0) QueryPerformanceCounter(&g_fpsStart);
    ++g_fpsFrames;
    LARGE_INTEGER t;
    QueryPerformanceCounter(&t);
    double dt = (double)(t.QuadPart - g_fpsStart.QuadPart) / (double)g_qpcFreq.QuadPart;
    if (dt >= 1.0) { g_fps = (double)g_fpsFrames / dt; g_fpsFrames = 0; }
    if (!g_t0Set) { g_t0 = t; g_t0Set = true; }
    g_showAlive = ((double)(t.QuadPart - g_t0.QuadPart) / (double)g_qpcFreq.QuadPart) < 10.0;

    HandleHotkeys();
    InstallClickHook();
    g_hitN = 0;  // hit rectangles are re-registered by this frame's draw; none may outlive a skipped draw
    if (g_frame == 1) Log("first swap observed (src=%d)", src);
    if (!g_overlayOn || g_drawFailures >= 3) return;
    if (!DrawOverlaySafe()) {
        g_hitN = 0;
        Log("overlay draw raised an exception (failure %ld/3); GL state may be affected", (long)g_drawFailures);
        if (g_drawFailures >= 3) Log("overlay disabled for this session");
    } else if (g_frame <= 3) {
        Log("drew frame %lu viewport=%d,%d,%d,%d", g_frame, g_lastVp[0], g_lastVp[1], g_lastVp[2], g_lastVp[3]);
    }
}

// ---- Hooked exports ----
extern "C" BOOL __stdcall wglSwapBuffers(HDC dc) {
    OnSwap(0);
    return ((BOOL(__stdcall*)(HDC))p_wglSwapBuffers)(dc);
}

extern "C" BOOL __stdcall wglSwapLayerBuffers(HDC dc, UINT planes) {
    OnSwap(1);
    return ((BOOL(__stdcall*)(HDC, UINT))p_wglSwapLayerBuffers)(dc, planes);
}

extern "C" DWORD __stdcall wglSwapMultipleBuffers(UINT n, const void* swaps) {
    OnSwap(2);
    return ((DWORD(__stdcall*)(UINT, const void*))p_wglSwapMultipleBuffers)(n, swaps);
}

// glFinish/glFlush: forwarded and counted only (diagnostic).
extern "C" void __stdcall glFinish(void) {
    ((PFN_v)p_glFinish)();
    InterlockedIncrement(&g_finishTotal);
}

extern "C" void __stdcall glFlush(void) {
    ((PFN_v)p_glFlush)();
    InterlockedIncrement(&g_flushTotal);
}

// ---- Matrix-call observers: forward to the real function first, then observe (never alter) ----
#define REAL(sig, n) ((sig)p_##n)

extern "C" void __stdcall glMatrixMode(unsigned m) {
    REAL(void(__stdcall*)(unsigned), glMatrixMode)(m);
    g_mode = m;
    TRACE("glMatrixMode %s", ModeName(m));
}

extern "C" void __stdcall glLoadIdentity(void) {
    ((PFN_v)p_glLoadIdentity)();
    if (g_mode == GL_PROJECTION) g_projIsPersp = false;
    TRACE("[%s] glLoadIdentity", ModeName(g_mode));
}

extern "C" void __stdcall glLoadMatrixf(const float* m) {
    REAL(void(__stdcall*)(const float*), glLoadMatrixf)(m);
    TrMat("glLoadMatrixf", m);
    if (g_mode == GL_PROJECTION) CheckProjection();
}

extern "C" void __stdcall glLoadMatrixd(const double* m) {
    REAL(void(__stdcall*)(const double*), glLoadMatrixd)(m);
    TrMatD("glLoadMatrixd", m);
    if (g_mode == GL_PROJECTION) CheckProjection();
}

extern "C" void __stdcall glMultMatrixf(const float* m) {
    REAL(void(__stdcall*)(const float*), glMultMatrixf)(m);
    TrMat("glMultMatrixf", m);
    if (g_mode == GL_PROJECTION) CheckProjection();
}

extern "C" void __stdcall glMultMatrixd(const double* m) {
    REAL(void(__stdcall*)(const double*), glMultMatrixd)(m);
    TrMatD("glMultMatrixd", m);
    if (g_mode == GL_PROJECTION) CheckProjection();
}

extern "C" void __stdcall glFrustum(double l, double r, double b, double t, double n, double f) {
    REAL(void(__stdcall*)(double, double, double, double, double, double), glFrustum)(l, r, b, t, n, f);
    TRACE("[%s] glFrustum l=%.4f r=%.4f b=%.4f t=%.4f n=%.4f f=%.4f", ModeName(g_mode), l, r, b, t, n, f);
    if (g_mode == GL_PROJECTION) CheckProjection();
}

extern "C" void __stdcall glOrtho(double l, double r, double b, double t, double n, double f) {
    REAL(void(__stdcall*)(double, double, double, double, double, double), glOrtho)(l, r, b, t, n, f);
    if (g_mode == GL_PROJECTION) g_projIsPersp = false;
    TRACE("[%s] glOrtho l=%.1f r=%.1f b=%.1f t=%.1f n=%.1f f=%.1f", ModeName(g_mode), l, r, b, t, n, f);
}

extern "C" void __stdcall glPushMatrix(void) {
    ((PFN_v)p_glPushMatrix)();
    TRACE("[%s] glPushMatrix", ModeName(g_mode));
    // Camera view heuristic: first non-identity modelview at a push while a perspective projection is current.
    if (g_mode == GL_MODELVIEW && g_projIsPersp && !g_vCaptured) {
        float m[16];
        GL_(GetFloatv, glGetFloatv)(GL_MODELVIEW_MATRIX, m);
        if (!IsIdentity(m)) {
            memcpy(g_V, m, sizeof m);
            memcpy(g_VP, g_P, sizeof g_P);  // projection that was current when the view was captured
            g_vCaptured = true;
            InterlockedIncrement(&g_vCaptures);
            TRACE("  -> view matrix candidate captured");
        }
    }
}

extern "C" void __stdcall glPopMatrix(void) {
    ((PFN_v)p_glPopMatrix)();
    TRACE("[%s] glPopMatrix", ModeName(g_mode));
    if (g_mode == GL_PROJECTION) CheckProjection();
}

// glPushAttrib/glPopAttrib also save/restore the matrix mode (GL_TRANSFORM_BIT), so mirror that.
extern "C" void __stdcall glPushAttrib(unsigned mask) {
    REAL(void(__stdcall*)(unsigned), glPushAttrib)(mask);
    if (g_attribDepth < 64) {
        g_attribStack[g_attribDepth].transform = (mask & 0x1000u) != 0;
        g_attribStack[g_attribDepth].mode = g_mode;
    }
    ++g_attribDepth;
    TRACE("glPushAttrib 0x%x", mask);
}

extern "C" void __stdcall glPopAttrib(void) {
    ((PFN_v)p_glPopAttrib)();
    if (g_attribDepth > 0) {
        --g_attribDepth;
        if (g_attribDepth < 64 && g_attribStack[g_attribDepth].transform) g_mode = g_attribStack[g_attribDepth].mode;
    }
    TRACE("glPopAttrib (mode now %s)", ModeName(g_mode));
}

extern "C" void __stdcall glRotatef(float a, float x, float y, float z) {
    REAL(void(__stdcall*)(float, float, float, float), glRotatef)(a, x, y, z);
    TRACE("[%s] glRotatef %.3f %.3f %.3f %.3f", ModeName(g_mode), a, x, y, z);
}

extern "C" void __stdcall glTranslatef(float x, float y, float z) {
    REAL(void(__stdcall*)(float, float, float), glTranslatef)(x, y, z);
    TRACE("[%s] glTranslatef %.3f %.3f %.3f", ModeName(g_mode), x, y, z);
}

extern "C" void __stdcall glScalef(float x, float y, float z) {
    REAL(void(__stdcall*)(float, float, float), glScalef)(x, y, z);
    TRACE("[%s] glScalef %.3f %.3f %.3f", ModeName(g_mode), x, y, z);
}

extern "C" void __stdcall glViewport(int x, int y, int w, int h) {
    REAL(void(__stdcall*)(int, int, int, int), glViewport)(x, y, w, h);
    TRACE("glViewport %d %d %d %d", x, y, w, h);
}

// Heartbeat: one log line every 5 s so a session can be diagnosed afterwards.
static DWORD WINAPI HeartbeatThread(LPVOID) {
    unsigned long last = 0;
    for (;;) {
        Sleep(5000);
        unsigned long f = g_frame;
        Log("heartbeat: swap=%ld layer=%ld multi=%ld finish=%ld flush=%ld frames=%lu (+%lu) fps=%.1f overlay=%d debug=%d "
            "failures=%ld vp=%dx%d cam=%d perspCaptures=%ld vCaptures=%ld mod='%s' scan=%d objs=%d icons=%d shown=%d/%d",
            (long)g_swapCount[0], (long)g_swapCount[1], (long)g_swapCount[2], (long)g_finishTotal, (long)g_flushTotal, f,
            f - last, g_fps, g_overlayOn, g_cfg.debug, (long)g_drawFailures, g_lastVp[2], g_lastVp[3], g_camValid ? 1 : 0,
            (long)g_perspCaptures, (long)g_vCaptures, g_modName, g_scanState, g_objCount, g_iconCount, g_shownMarkers,
            g_moduleMarkers);
        last = f;
        DumpQuestState();
    }
    return 0;
}

BOOL APIENTRY DllMain(HMODULE hModule, DWORD reason, LPVOID reserved) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(hModule);
        QueryPerformanceFrequency(&g_qpcFreq);
        BuildPaths();
        Log("=== proxy attach (Milestone A rev 2) ===");
        LoadConfig();
        g_ready = LoadReal();
        Log("ready=%d", g_ready);
        if (g_ready) {
            StartQuestLoad();
            CreateThread(nullptr, 0, HeartbeatThread, nullptr, 0, nullptr);
            if (g_cfg.chainDll[0]) CreateThread(nullptr, 0, ChainThread, nullptr, 0, nullptr);
        }
    } else if (reason == DLL_PROCESS_DETACH) {
        // At process exit (reserved != NULL) other threads are already dead and may have held CRT locks:
        // do no I/O there. The heartbeat's last line is enough for diagnosis.
        if (!reserved) Log("proxy detach after %lu frames", g_frame);
    }
    return TRUE;
}
