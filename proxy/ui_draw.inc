// ui_draw.inc - included by proxy.cpp after the quest engine. Overlay art: ornate quest icons, GDI-rendered
// font atlas, quest tracker panel and the 3D guide arrow. Screen-space immediate-mode GL, drawn only inside the
// guarded draw pass. Read-only with respect to the game.

typedef void (__stdcall *PFN_GenTextures)(int, unsigned*);
typedef void (__stdcall *PFN_BindTexture)(unsigned, unsigned);
typedef void (__stdcall *PFN_TexImage2D)(unsigned, int, int, int, int, int, unsigned, unsigned, const void*);
typedef void (__stdcall *PFN_TexParameteri)(unsigned, unsigned, int);
typedef void (__stdcall *PFN_TexEnvi)(unsigned, unsigned, int);
typedef void (__stdcall *PFN_TexCoord2f)(float, float);
typedef void (__stdcall *PFN_PixelStorei)(unsigned, int);

#define GL_TRIANGLES 0x0004
#define GL_TRIANGLE_FAN 0x0006

static float NowSec() {
    LARGE_INTEGER t;
    QueryPerformanceCounter(&t);
    return (float)fmod((double)t.QuadPart / (double)g_qpcFreq.QuadPart, 3600.0);
}

// ------------------------------------------------------------------ font atlas (GDI, loaded dynamically) ----
struct KBmpHdr { DWORD size; LONG w, h; WORD planes, bpp; DWORD comp, sizeImg; LONG xpm, ypm; DWORD clrUsed, clrImp; };
typedef HDC (WINAPI *PF_CCDC)(HDC);
typedef HBITMAP (WINAPI *PF_CDIB)(HDC, const void*, UINT, void**, HANDLE, DWORD);
typedef HGDIOBJ (WINAPI *PF_SelObj)(HDC, HGDIOBJ);
typedef HFONT (WINAPI *PF_CFontA)(int, int, int, int, int, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD, LPCSTR);
typedef int (WINAPI *PF_SetBk)(HDC, int);
typedef COLORREF (WINAPI *PF_SetTc)(HDC, COLORREF);
typedef BOOL (WINAPI *PF_TextOutA)(HDC, int, int, LPCSTR, int);
typedef BOOL (WINAPI *PF_GetExt)(HDC, LPCSTR, int, SIZE*);
typedef BOOL (WINAPI *PF_DelObj)(HGDIOBJ);
typedef BOOL (WINAPI *PF_DelDC)(HDC);
typedef BOOL (WINAPI *PF_GdiFlush)(void);

static const int ATL_W = 1024, ATL_H = 512, ATL_COLS = 16;
static unsigned g_fontTex = 0;
static int g_fontPx = 0, g_fontCell = 0, g_fontCellH = 0;
static float g_fontAdv[96];
static bool g_fontFail = false;
static int g_fontWant = 21;          // wanted atlas px for the current screen; valid even when the build failed
static int g_fontFailCount = 0;
static unsigned long g_fontRetryFrame = 0;

static bool BuildFontAtlas(int px) {
    HMODULE g32 = LoadLibraryA("gdi32.dll");
    if (!g32) return false;
    PF_CCDC fCCDC = (PF_CCDC)GetProcAddress(g32, "CreateCompatibleDC");
    PF_CDIB fCDIB = (PF_CDIB)GetProcAddress(g32, "CreateDIBSection");
    PF_SelObj fSel = (PF_SelObj)GetProcAddress(g32, "SelectObject");
    PF_CFontA fFont = (PF_CFontA)GetProcAddress(g32, "CreateFontA");
    PF_SetBk fBk = (PF_SetBk)GetProcAddress(g32, "SetBkMode");
    PF_SetTc fTc = (PF_SetTc)GetProcAddress(g32, "SetTextColor");
    PF_TextOutA fOut = (PF_TextOutA)GetProcAddress(g32, "TextOutA");
    PF_GetExt fExt = (PF_GetExt)GetProcAddress(g32, "GetTextExtentPoint32A");
    PF_DelObj fDelO = (PF_DelObj)GetProcAddress(g32, "DeleteObject");
    PF_DelDC fDelDC = (PF_DelDC)GetProcAddress(g32, "DeleteDC");
    PF_GdiFlush fFlush = (PF_GdiFlush)GetProcAddress(g32, "GdiFlush");
    if (!fCCDC || !fCDIB || !fSel || !fFont || !fBk || !fTc || !fOut || !fExt || !fDelO || !fDelDC) return false;

    if (px < 12) px = 12;
    if (px > 50) px = 50;
    int cw = px + 8, chh = (int)((float)px * 1.32f) + 8;
    if (cw * ATL_COLS > ATL_W || chh * 6 > ATL_H) return false;

    int pbo = 0, align = 4, rowLen = 0, skipPx = 0, skipRows = 0;
    GL_(GetIntegerv, glGetIntegerv)(0x88EF, &pbo);  // GL_PIXEL_UNPACK_BUFFER_BINDING
    GL_(GetError, glGetError)();
    if (pbo) return false;
    GL_(GetIntegerv, glGetIntegerv)(0x0CF5, &align);  // GL_UNPACK_ALIGNMENT
    GL_(GetIntegerv, glGetIntegerv)(0x0CF2, &rowLen);
    GL_(GetIntegerv, glGetIntegerv)(0x0CF4, &skipPx);
    GL_(GetIntegerv, glGetIntegerv)(0x0CF3, &skipRows);

    HDC dc = fCCDC(nullptr);
    if (!dc) return false;
    KBmpHdr bi = {sizeof(KBmpHdr), ATL_W, -ATL_H, 1, 32, 0, 0, 0, 0, 0, 0};
    void* bits = nullptr;
    HBITMAP bmp = fCDIB(dc, &bi, 0, &bits, nullptr, 0);
    if (!bmp || !bits) { fDelDC(dc); return false; }
    HGDIOBJ oldBmp = fSel(dc, bmp);
    HFONT font = fFont(-px, 0, 0, 0, 600, 0, 0, 0, 0, 0, 0, 4 /*ANTIALIASED_QUALITY*/, 0, "Segoe UI");
    HGDIOBJ oldFont = font ? fSel(dc, font) : nullptr;
    fBk(dc, 1);
    fTc(dc, 0x00FFFFFF);
    memset(bits, 0, (size_t)ATL_W * ATL_H * 4);
    for (int i = 0; i < 95; ++i) {
        char c = (char)(32 + i);
        int cx = (i % ATL_COLS) * cw, cy = (i / ATL_COLS) * chh;
        SIZE sz = {0, 0};
        fExt(dc, &c, 1, &sz);
        g_fontAdv[i] = (float)(sz.cx > 0 ? sz.cx : px / 3);
        fOut(dc, cx + 3, cy + 2, &c, 1);
    }
    if (fFlush) fFlush();
    unsigned char* alpha = (unsigned char*)malloc((size_t)ATL_W * ATL_H);
    bool ok = alpha != nullptr;
    if (ok) {
        const unsigned char* src = (const unsigned char*)bits;
        for (int i = 0; i < ATL_W * ATL_H; ++i) {
            unsigned char b = src[i * 4], g = src[i * 4 + 1], r = src[i * 4 + 2];
            unsigned char m = b > g ? b : g;
            alpha[i] = m > r ? m : r;
        }
    }
    if (oldFont) fSel(dc, oldFont);
    fSel(dc, oldBmp);
    if (font) fDelO(font);
    fDelO(bmp);
    fDelDC(dc);
    if (!ok) return false;

    if (!g_fontTex) GL_(GenTextures, glGenTextures)(1, &g_fontTex);
    GL_(BindTexture, glBindTexture)(GL_TEXTURE_2D, g_fontTex);
    GL_(TexParameteri, glTexParameteri)(GL_TEXTURE_2D, 0x2801, 0x2601);  // MIN_FILTER LINEAR
    GL_(TexParameteri, glTexParameteri)(GL_TEXTURE_2D, 0x2800, 0x2601);  // MAG_FILTER LINEAR
    GL_(TexParameteri, glTexParameteri)(GL_TEXTURE_2D, 0x2802, 0x812F);  // WRAP_S CLAMP_TO_EDGE
    GL_(TexParameteri, glTexParameteri)(GL_TEXTURE_2D, 0x2803, 0x812F);
    GL_(PixelStorei, glPixelStorei)(0x0CF5, 1);
    GL_(PixelStorei, glPixelStorei)(0x0CF2, 0);
    GL_(PixelStorei, glPixelStorei)(0x0CF4, 0);
    GL_(PixelStorei, glPixelStorei)(0x0CF3, 0);
    GL_(TexImage2D, glTexImage2D)(GL_TEXTURE_2D, 0, 0x1906, ATL_W, ATL_H, 0, 0x1906, 0x1401, alpha);  // GL_ALPHA
    GL_(PixelStorei, glPixelStorei)(0x0CF5, align);
    GL_(PixelStorei, glPixelStorei)(0x0CF2, rowLen);
    GL_(PixelStorei, glPixelStorei)(0x0CF4, skipPx);
    GL_(PixelStorei, glPixelStorei)(0x0CF3, skipRows);
    free(alpha);
    if (GL_(GetError, glGetError)() != 0) return false;
    g_fontPx = px;
    g_fontCell = cw;
    g_fontCellH = chh;
    return true;
}

// Make sure an atlas for this screen height exists. Returns false when text must fall back to the bitmap font.
typedef HANDLE (WINAPI *PFN_GetCurrentContext)(void);
typedef unsigned char (__stdcall *PFN_IsTexture)(unsigned);
static bool EnsureFont(int h) {
    // The game recreates its GL context / texture objects when it loads an area. A stale texture name then renders as
    // solid white blocks, so the atlas is rebuilt whenever the context, the texture object or the area changes.
    {
        static HANDLE lastCtx = nullptr;
        static char lastMod[20] = {0};
        HANDLE ctx = p_wglGetCurrentContext ? ((PFN_GetCurrentContext)p_wglGetCurrentContext)() : nullptr;
        bool stale = (ctx != lastCtx) || strcmp(lastMod, g_modName) != 0 ||
                     (g_fontTex && p_glIsTexture && !((PFN_IsTexture)p_glIsTexture)(g_fontTex));
        if (stale && g_fontTex) { g_fontTex = 0; g_fontPx = 0; g_fontFail = false; g_fontFailCount = 0; }
        lastCtx = ctx;
        memcpy(lastMod, g_modName, sizeof lastMod);
    }
    int px = (int)floorf(21.0f * (float)h / 1080.0f + 0.5f);
    if (px < 13) px = 13;
    if (px > 50) px = 50;
    g_fontWant = px;
    if (g_fontTex && px == g_fontPx) return true;
    if (g_fontFail) {  // transient failures are retried a few times, a few seconds apart
        if (g_fontFailCount >= 5 || g_frame < g_fontRetryFrame) return false;
    }
    if (BuildFontAtlas(px)) { g_fontFail = false; Log("font atlas built: %d px (Segoe UI)", g_fontPx); return true; }
    g_fontFail = true;
    ++g_fontFailCount;
    g_fontRetryFrame = g_frame + 300;
    Log("font atlas failed (attempt %d); using the built-in bitmap font meanwhile", g_fontFailCount);
    return false;
}

static float FWidth(const char* s, float sc) {
    float w = 0;
    for (; *s; ++s) { unsigned char c = (unsigned char)*s; if (c >= 32 && c < 127) w += g_fontAdv[c - 32]; }
    return w * sc;
}
static float FLine(float sc) { return (float)g_fontWant * 1.32f * sc; }

// Textured text pass. Draws one string; the caller has the font texture bound and TEXTURE_2D enabled.
static void FTextRaw(float x, float y, const char* s, float sc) {
    GL_(Begin, glBegin)(GL_QUADS);
    for (; *s; ++s) {
        unsigned char c = (unsigned char)*s;
        if (c < 32 || c >= 127) continue;
        int i = c - 32;
        float adv = g_fontAdv[i];
        if (c != ' ') {
            float cx = (float)((i % ATL_COLS) * g_fontCell), cy = (float)((i / ATL_COLS) * g_fontCellH);
            float u0 = (cx + 2.0f) / ATL_W, u1 = (cx + 4.0f + adv) / ATL_W;
            float v0 = (cy + 1.0f) / ATL_H, v1 = (cy + 1.0f + (float)g_fontPx * 1.32f + 2.0f) / ATL_H;
            float x0 = x - 1.0f * sc, x1 = x0 + (adv + 2.0f) * sc;
            float y0 = y - 1.0f * sc, y1 = y0 + ((float)g_fontPx * 1.32f + 2.0f) * sc;
            ((PFN_TexCoord2f)p_glTexCoord2f)(u0, v0); V(x0, y0);
            ((PFN_TexCoord2f)p_glTexCoord2f)(u1, v0); V(x1, y0);
            ((PFN_TexCoord2f)p_glTexCoord2f)(u1, v1); V(x1, y1);
            ((PFN_TexCoord2f)p_glTexCoord2f)(u0, v1); V(x0, y1);
        }
        x += adv * sc;
    }
    GL_(End, glEnd)();
}

static void TexOn() {
    GL_(Enable, glEnable)(GL_TEXTURE_2D);
    GL_(BindTexture, glBindTexture)(GL_TEXTURE_2D, g_fontTex);
    GL_(TexEnvi, glTexEnvi)(0x2300, 0x2200, 0x2100);  // TEXTURE_ENV, MODE, MODULATE
}
static void TexOff() { GL_(Enable, glDisable)(GL_TEXTURE_2D); }

// Shadowed text. fall back to the 5x7 font if the atlas is unavailable.
static void FText(float x, float y, const char* s, float sc, float r, float g, float b, float a, float shadow) {
    if (g_fontFail || !g_fontTex || g_fontPx != g_fontWant) {
        float px = floorf(sc * (float)g_fontWant / 7.0f);
        if (px < 1.0f) px = 1.0f;
        char up[128];
        size_t n = 0;
        for (; s[n] && n < 127; ++n) up[n] = (char)toupper((unsigned char)s[n]);
        up[n] = 0;
        GL_(Begin, glBegin)(GL_QUADS);
        Col(0, 0, 0, a * 0.8f);
        Text(x + 1.0f, y + 1.0f, px, up);
        Col(r, g, b, a);
        Text(x, y, px, up);
        GL_(End, glEnd)();
        return;
    }
    TexOn();
    Col(0.0f, 0.0f, 0.0f, a * 0.85f);
    FTextRaw(x + shadow, y + shadow, s, sc);
    Col(r, g, b, a);
    FTextRaw(x, y, s, sc);
    TexOff();
}
static float TWidth(const char* s, float sc) {
    if (g_fontFail || !g_fontTex || g_fontPx != g_fontWant) return TextWidth(s, floorf(sc * (float)g_fontWant / 7.0f < 1.0f ? 1.0f : sc * (float)g_fontWant / 7.0f));
    return FWidth(s, sc);
}

// ------------------------------------------------------------------ shape helpers ----
static void Tri(float x0, float y0, float x1, float y1, float x2, float y2) { V(x0, y0); V(x1, y1); V(x2, y2); }
static void ColA(const float* c, float a) { Col(c[0], c[1], c[2], c[3] * a); }

// Diamond split into four triangles with a different colour per quadrant: gives a bevelled look.
static void BevelDiamond(float cx, float cy, float s, const float* top, const float* right, const float* bot, const float* left) {
    GL_(Begin, glBegin)(GL_TRIANGLES);
    Col(top[0], top[1], top[2], top[3]);    Tri(cx, cy, cx - s, cy, cx, cy - s);
    Col(right[0], right[1], right[2], right[3]); Tri(cx, cy, cx, cy - s, cx + s, cy);
    Col(bot[0], bot[1], bot[2], bot[3]);    Tri(cx, cy, cx + s, cy, cx, cy + s);
    Col(left[0], left[1], left[2], left[3]); Tri(cx, cy, cx, cy + s, cx - s, cy);
    GL_(End, glEnd)();
}
// Diamond with a coloured centre fading to a different edge colour.
static void RadialDiamond(float cx, float cy, float s, const float* c0, const float* c1) {
    GL_(Begin, glBegin)(GL_TRIANGLE_FAN);
    Col(c0[0], c0[1], c0[2], c0[3]); V(cx, cy);
    Col(c1[0], c1[1], c1[2], c1[3]);
    V(cx, cy - s); V(cx + s, cy); V(cx, cy + s); V(cx - s, cy); V(cx, cy - s);
    GL_(End, glEnd)();
}
static void ThickLine(float x0, float y0, float x1, float y1, float t) {
    float dx = x1 - x0, dy = y1 - y0, l = sqrtf(dx * dx + dy * dy);
    if (l < 0.001f) return;
    float nx = -dy / l * t * 0.5f, ny = dx / l * t * 0.5f;
    V(x0 + nx, y0 + ny); V(x1 + nx, y1 + ny); V(x1 - nx, y1 - ny); V(x0 - nx, y0 - ny);
    // round-ish joint
    float h = t * 0.5f;
    V(x1 - h, y1 - h); V(x1 + h, y1 - h); V(x1 + h, y1 + h); V(x1 - h, y1 + h);
}
static void Glyph3(float cx, float cy, float s, char glyph, float t, const float* col) {  // vector '!' or '?'
    GL_(Begin, glBegin)(GL_QUADS);
    Col(col[0], col[1], col[2], col[3]);
    float th = 0.17f * s;
    if (glyph == '!') {
        // tapered bar + dot
        V(cx - 0.12f * s, cy - 0.52f * s); V(cx + 0.12f * s, cy - 0.52f * s);
        V(cx + 0.065f * s, cy + 0.14f * s); V(cx - 0.065f * s, cy + 0.14f * s);
    } else {
        float c0y = cy - 0.20f * s, R = 0.29f * s;
        float px0 = 0, py0 = 0;
        bool first = true;
        for (int a = 200; a >= -40; a -= 20) {
            float rad = (float)a * 3.14159265f / 180.0f;
            float x = cx + R * cosf(rad), y = c0y - R * sinf(rad);
            if (!first) ThickLine(px0, py0, x, y, th);
            px0 = x; py0 = y; first = false;
        }
        ThickLine(px0, py0, cx, cy + 0.12f * s, th);
    }
    // dot
    float dy = cy + 0.40f * s, dr = 0.105f * s;
    V(cx - dr, dy - dr); V(cx + dr, dy - dr); V(cx + dr, dy + dr); V(cx - dr, dy + dr);
    (void)t;
    GL_(End, glEnd)();
}

// ------------------------------------------------------------------ KOTOR-style HUD palette ----
// Sampled from the game's own interface: near-black translucent buttons with teal-green rounded borders and mint glyphs.
static const float C_BORDER[4]  = {0.09f, 0.47f, 0.39f, 1.0f};
static const float C_BORDER_HI[4] = {0.17f, 0.76f, 0.63f, 1.0f};
static const float C_FILL_T[4]  = {0.045f, 0.085f, 0.080f, 0.93f};
static const float C_FILL_B[4]  = {0.008f, 0.025f, 0.022f, 0.93f};
static const float C_MINT[4]    = {0.55f, 0.92f, 0.84f, 1.0f};
static const float C_AMBER[4]   = {1.00f, 0.80f, 0.25f, 1.0f};

// Rounded rectangle as a triangle fan; top and bottom colours blend vertically.
static void RRect(float cx, float cy, float hw, float hh, float r, const float* top, const float* bot) {
    if (r > hw) r = hw;
    if (r > hh) r = hh;
    const int SEG = 6;
    GL_(Begin, glBegin)(GL_TRIANGLE_FAN);
    Col((top[0] + bot[0]) * 0.5f, (top[1] + bot[1]) * 0.5f, (top[2] + bot[2]) * 0.5f, (top[3] + bot[3]) * 0.5f);
    V(cx, cy);
    const float ccx[4] = {cx + hw - r, cx - hw + r, cx - hw + r, cx + hw - r};
    const float ccy[4] = {cy - hh + r, cy - hh + r, cy + hh - r, cy + hh - r};
    const float a0[4] = {-90.0f, 180.0f, 90.0f, 0.0f};  // top-right, top-left, bottom-left, bottom-right (screen y down)
    // walk: top-right corner (from -90 to 0), bottom-right (0..90), bottom-left (90..180), top-left (180..270)
    const int order[4] = {0, 3, 2, 1};
    const float start[4] = {-90.0f, 0.0f, 90.0f, 180.0f};
    (void)a0;
    for (int q = 0; q < 4; ++q) {
        int c = order[q];
        for (int i = 0; i <= SEG; ++i) {
            float a = (start[q] + 90.0f * (float)i / (float)SEG) * 3.14159265f / 180.0f;
            float x = ccx[c] + r * cosf(a), y = ccy[c] + r * sinf(a);
            float t = (y - (cy - hh)) / (2.0f * hh);
            if (t < 0) t = 0; if (t > 1) t = 1;
            Col(top[0] + (bot[0] - top[0]) * t, top[1] + (bot[1] - top[1]) * t, top[2] + (bot[2] - top[2]) * t, top[3] + (bot[3] - top[3]) * t);
            V(x, y);
        }
    }
    // close the fan on the first vertex
    {
        float a = -90.0f * 3.14159265f / 180.0f;
        float x = ccx[0] + r * cosf(a), y = ccy[0] + r * sinf(a);
        Col(top[0], top[1], top[2], top[3]);
        V(x, y);
    }
    GL_(End, glEnd)();
}

// A HUD-style framed button: dark fill, teal rounded border.
static void HudBox(float cx, float cy, float hw, float hh, float r, float bw, float a) {
    float dark[4] = {0, 0, 0, 0.55f * a};
    RRect(cx, cy, hw + bw * 0.6f, hh + bw * 0.6f, r + bw * 0.6f, dark, dark);
    float t[4] = {C_BORDER_HI[0], C_BORDER_HI[1], C_BORDER_HI[2], a}, b[4] = {C_BORDER[0], C_BORDER[1], C_BORDER[2], a};
    RRect(cx, cy, hw, hh, r, t, b);
    float ft[4] = {C_FILL_T[0], C_FILL_T[1], C_FILL_T[2], C_FILL_T[3] * a}, fb[4] = {C_FILL_B[0], C_FILL_B[1], C_FILL_B[2], C_FILL_B[3] * a};
    RRect(cx, cy, hw - bw, hh - bw, r > bw ? r - bw : 0.0f, ft, fb);
}

// World quest icon in the game's button style. (cx,cy) = centre, s = half-width. '!' amber glyph, '?' mint glyph.
static void KotorIcon(float cx, float cy, float s, char kind, float pulse, bool tail) {
    float hw = s * 0.95f, hh = s * 1.10f, r = s * 0.46f;
    float bw = s * 0.15f;
    if (bw < 1.5f) bw = 1.5f;
    float glow[4] = {0.15f, 0.75f, 0.62f, 0.22f * pulse};
    RRect(cx, cy, hw + s * 0.55f, hh + s * 0.55f, r + s * 0.55f, glow, glow);
    if (tail) {
        GL_(Begin, glBegin)(GL_TRIANGLES);
        Col(0, 0, 0, 0.8f);  Tri(cx - 0.36f * s, cy + hh - 0.1f * s, cx + 0.36f * s, cy + hh - 0.1f * s, cx, cy + hh + 0.62f * s);
        Col(C_BORDER_HI[0], C_BORDER_HI[1], C_BORDER_HI[2], 1.0f);
        Tri(cx - 0.28f * s, cy + hh - 0.1f * s, cx + 0.28f * s, cy + hh - 0.1f * s, cx, cy + hh + 0.46f * s);
        GL_(End, glEnd)();
    }
    HudBox(cx, cy, hw, hh, r, bw, 1.0f);
    float gl[4];
    const float* gc = (kind == '!') ? C_AMBER : C_MINT;
    gl[0] = gc[0]; gl[1] = gc[1]; gl[2] = gc[2]; gl[3] = 1.0f;
    float sh[4] = {0, 0, 0, 0.6f};
    Glyph3(cx + 0.03f * s, cy + 0.04f * s, s * 0.98f, kind, 0, sh);
    Glyph3(cx, cy + 0.01f * s, s * 0.98f, kind, 0, gl);
}

// ------------------------------------------------------------------ tracker ----
struct TRow {
    char plot[40];
    char title[96];
    const char* text;   // points into the (never freed) quest databases
    char icon;          // '!' available here, '?' in the journal
    int obj;            // index in g_objs of the nearest target in this area, or -1
    float dist;
    int target;         // object the arrow points at: obj, or the exit of this area that leads towards the quest (-1 = none)
    float tdist;        // distance to target
    bool isStep;        // text comes from a hand-written sub-step
    bool route;         // target is an exit, not the quest object itself
    char exitText[64];
};
struct RouteCache { char plot[40]; char mod[20]; bool ok; char tag[64]; char text[64]; unsigned char type; unsigned long frame; };
static RouteCache g_rc[128];
static int g_rcCount = 0;
static TRow g_rows[96];
static int g_rowCount = 0;
static char g_pinQuest[40] = {0};   // plot tag of the quest the player chose to track; empty = nearest
static bool g_cycleReq = false;
static bool g_trackerOn = true;
static int g_tracked = -1;           // index into g_rows of the tracked quest (-1 = none in this area)
static int g_scroll = 0;


// click handling (see the window procedure in proxy.cpp)
struct Hit { float x0, y0, x1, y1; int act, idx; char plot[40]; };
static Hit g_hits[32];
static int g_hitN = 0;
static volatile LONG g_clickAct = 0, g_clickIdx = 0;
static char g_clickPlot[40] = {0};

static const JQuest* FindJQ(const char* plot) {
    JournalDB* j = g_jdb;
    if (!j) return nullptr;
    auto it = j->find(Lower(plot));
    return it == j->end() ? nullptr : &it->second;
}

static void BuildRows() {
    g_rowCount = 0;
    g_tracked = -1;
    if (g_uiMenu || g_uiConv || g_scanState != 1 || !g_modName[0] || !g_stateOk) { g_cycleReq = false; return; }  // same hiding rules as the icons
    // 1) every active quest in the journal
    for (int i = 0; i < g_jrCount && g_rowCount < 90; ++i) {
        int st = g_jr[i].state;
        if (st <= 0) continue;
        const JQuest* q = FindJQ(g_jr[i].plot);
        if (!q || q->name.empty()) continue;
        const JState* cs = q->StateFor(st);
        if (cs && cs->end) continue;  // finished
        TRow& r = g_rows[g_rowCount++];
        memset(&r, 0, sizeof r);
        strncpy(r.plot, g_jr[i].plot, 39);
        for (char* c = r.plot; *c; ++c) *c = (char)tolower((unsigned char)*c);
        strncpy(r.title, q->name.c_str(), 95);
        r.text = cs ? cs->text.c_str() : "";
        r.icon = '?';
        r.obj = -1;
        r.dist = 1e9f;
        r.target = -1;
        const QMarker* stepM = nullptr;
        r.tdist = 1e9f;
        for (int k = 0; k < g_trkCount; ++k) {
            const QMarker* m = g_trk[k].m;
            if (!m || _stricmp(m->quest.c_str(), g_jr[i].plot)) continue;
            const ObjInfo& o = g_objs[g_trk[k].obj];
            float dx = o.pos[0] - g_pcPos[0], dy = o.pos[1] - g_pcPos[1], dz = o.pos[2] - g_pcPos[2];
            float d = g_havePC ? sqrtf(dx * dx + dy * dy + dz * dz) : 0.0f;
            if (d < r.dist) { r.dist = d; r.obj = g_trk[k].obj; }
            if (m->step && !stepM) stepM = m;
        }
        if (stepM) { r.text = stepM->text.c_str(); r.isStep = true; }
        if (r.obj >= 0) { r.target = r.obj; r.tdist = r.dist; }
        else {  // not in this area: find the exit that leads towards it (cached, refreshed every 30 frames, a few per frame)
            RouteCache* rc = nullptr;
            for (int c = 0; c < g_rcCount; ++c) if (!strcmp(g_rc[c].plot, r.plot)) { rc = &g_rc[c]; break; }
            static int budget = 0;
            static unsigned long budgetFrame = 0;
            if (budgetFrame != g_frame) { budgetFrame = g_frame; budget = 3; }
            bool stale = !rc || strcmp(rc->mod, g_modName) || g_frame - rc->frame > 30;
            if (stale && budget > 0) {
                --budget;
                if (!rc && g_rcCount < 128) { rc = &g_rc[g_rcCount++]; memset(rc, 0, sizeof *rc); strncpy(rc->plot, r.plot, 39); }
                if (rc) {
                    std::string tg, tx;
                    unsigned char ty = 0;
                    bool ok = FindRouteExit(r.plot, &tg, &ty, &tx);
                    if (ok != rc->ok || strcmp(rc->mod, g_modName) || strcmp(rc->tag, tg.c_str()))
                        Log("route: quest '%s' in '%s' -> %s%s%s", r.plot, g_modName, ok ? "exit " : "none", ok ? tg.c_str() : "", ok ? (" (" + tx + ")").c_str() : "");
                    rc->ok = ok;
                    strncpy(rc->mod, g_modName, 19); rc->mod[19] = 0;
                    strncpy(rc->tag, tg.c_str(), 63); rc->tag[63] = 0;
                    strncpy(rc->text, tx.c_str(), 63); rc->text[63] = 0;
                    rc->type = ty;
                    rc->frame = g_frame;
                }
            }
            if (rc && rc->ok && !strcmp(rc->mod, g_modName)) {  // never reuse a route computed for another area
                int best = -1;
                float bd = 1e9f;
                for (int oi = 0; oi < g_objCount; ++oi) {
                    const ObjInfo& o = g_objs[oi];
                    if (o.type != rc->type || _stricmp(o.tag, rc->tag)) continue;
                    float dx = o.pos[0] - g_pcPos[0], dy = o.pos[1] - g_pcPos[1], dz = o.pos[2] - g_pcPos[2];
                    float d = sqrtf(dx * dx + dy * dy + dz * dz);
                    if (d < bd) { bd = d; best = oi; }
                }
                if (best >= 0) { r.target = best; r.tdist = bd; r.route = true; strncpy(r.exitText, rc->text, 63); r.exitText[63] = 0; }
            }
        }
    }
    // 2) quests that can be started right here
    for (int k = 0; k < g_trkCount && g_rowCount < 95; ++k) {
        if (!g_trk[k].m || g_trk[k].m->icon != '!') continue;
        const QMarker* m = g_trk[k].m;
        bool dup = false;
        for (int j = 0; j < g_rowCount; ++j) if (!_stricmp(g_rows[j].plot, m->quest.c_str())) { dup = true; break; }
        if (dup) continue;
        const ObjInfo& o = g_objs[g_trk[k].obj];
        float dx = o.pos[0] - g_pcPos[0], dy = o.pos[1] - g_pcPos[1], dz = o.pos[2] - g_pcPos[2];
        TRow& r = g_rows[g_rowCount++];
        memset(&r, 0, sizeof r);
        strncpy(r.plot, m->quest.c_str(), 39);
        for (char* c = r.plot; *c; ++c) *c = (char)tolower((unsigned char)*c);
        strncpy(r.title, m->title.empty() ? m->quest.c_str() : m->title.c_str(), 95);
        r.text = "A new quest is available here.";
        r.icon = '!';
        r.obj = g_trk[k].obj;
        r.dist = g_havePC ? sqrtf(dx * dx + dy * dy + dz * dz) : 0.0f;
        r.target = r.obj;
        r.tdist = r.dist;
    }
    // sort: in this area first (nearest first), then the rest by title
    for (int i = 1; i < g_rowCount; ++i) {
        TRow t = g_rows[i];
        int j = i - 1;
        auto before = [](const TRow& a, const TRow& b) {  // true if a sorts before b: here, then via an exit, then the rest
            int ra = a.obj >= 0 ? 0 : (a.target >= 0 ? 1 : 2), rb = b.obj >= 0 ? 0 : (b.target >= 0 ? 1 : 2);
            if (ra != rb) return ra < rb;
            if (ra < 2) return a.tdist < b.tdist;
            return _stricmp(a.title, b.title) < 0;
        };
        while (j >= 0 && before(t, g_rows[j])) { g_rows[j + 1] = g_rows[j]; --j; }
        g_rows[j + 1] = t;
    }
    if (g_rowCount == 0) return;
    // tracked quest: the player's pick, else the nearest one in this area
    if (g_pinQuest[0]) {
        for (int i = 0; i < g_rowCount; ++i) if (!_stricmp(g_rows[i].plot, g_pinQuest)) { g_tracked = i; break; }
    }
    if (g_cycleReq) {
        g_cycleReq = false;
        int next = -1;
        for (int step = 1; step <= g_rowCount; ++step) {
            int i = ((g_tracked < 0 ? -1 : g_tracked) + step) % g_rowCount;
            if (g_rows[i].target >= 0) { next = i; break; }
        }
        if (next >= 0) { g_tracked = next; strncpy(g_pinQuest, g_rows[next].plot, 39); g_pinQuest[39] = 0; }
    }
    if (g_tracked >= 0 && g_rows[g_tracked].target < 0) g_tracked = -1;  // a pinned quest with nothing to point at here: fall back (the pin stays)
    if (g_tracked < 0) { for (int i = 0; i < g_rowCount; ++i) if (g_rows[i].target >= 0) { g_tracked = i; break; } }  // nearest here, else the first quest with a known exit
}

static int WrapLines(const char* s, float maxw, float sc, char out[][160], int maxLines) {
    int n = 0;
    char cur[160] = {0};
    std::string word;
    std::string text = s ? s : "";
    text += ' ';
    for (char c : text) {
        if (c != ' ') { word += c; continue; }
        if (word.empty()) continue;
        std::string trial = cur[0] ? std::string(cur) + " " + word : word;
        if (cur[0] && TWidth(trial.c_str(), sc) > maxw) {
            if (n + 1 >= maxLines) {
                std::string t = std::string(cur) + "...";
                strncpy(out[n], t.c_str(), 159); out[n][159] = 0; ++n;
                return n;
            }
            strncpy(out[n], cur, 159); out[n][159] = 0; ++n;
            strncpy(cur, word.c_str(), 159); cur[159] = 0;
        } else {
            strncpy(cur, trial.c_str(), 159); cur[159] = 0;
        }
        word.clear();
    }
    if (cur[0] && n < maxLines) { strncpy(out[n], cur, 159); out[n][159] = 0; ++n; }
    return n;
}

static void TrackerHit(float x0, float y0, float x1, float y1, int act, int idx, const char* plot = nullptr) {
    if (g_hitN >= 32) return;
    Hit& hh = g_hits[g_hitN++];
    hh.x0 = x0; hh.y0 = y0; hh.x1 = x1; hh.y1 = y1; hh.act = act; hh.idx = idx;
    hh.plot[0] = 0;
    if (plot) { strncpy(hh.plot, plot, 39); hh.plot[39] = 0; }
}

static void DrawTracker(int w, int h, float k) {
    // apply a click made since the last frame
    LONG act = InterlockedExchange(&g_clickAct, 0), cidx = g_clickIdx;
    g_hitN = 0;
    (void)cidx;
    if (act == 1 && g_clickPlot[0]) {  // rows are identified by quest tag, not index: the order can change between frames
        char tag[40];
        strncpy(tag, g_clickPlot, 39); tag[39] = 0;
        g_clickPlot[0] = 0;
        if (g_pinQuest[0] && !_stricmp(g_pinQuest, tag)) g_pinQuest[0] = 0;  // clicking the tracked quest un-pins it
        else { strncpy(g_pinQuest, tag, 39); g_pinQuest[39] = 0; }
        BuildRows();
    } else if (act == 2) { if (g_scroll > 0) --g_scroll; }
    else if (act == 3) { ++g_scroll; }
    if (!g_trackerOn || g_rowCount == 0) return;
    EnsureFont(h);
    const float fl = FLine(1.0f);
    const float pad = 11.0f * k, gap = 7.0f * k;
    const float W = 400.0f * k;
    const int maxRows = 7;
    int maxScroll = g_rowCount > maxRows ? g_rowCount - maxRows : 0;
    if (g_scroll > maxScroll) g_scroll = maxScroll;
    int first = g_scroll;
    int rows = g_rowCount - first < maxRows ? g_rowCount - first : maxRows;

    struct RL { char tl[96]; char ob[6][160]; int nOb; };
    RL lay[maxRows];
    float totalH = pad + fl * 0.95f + gap;
    float textW = W - 2 * pad - 30.0f * k - 4.0f * k;  // full row width; titles additionally reserve room for the distance label
    for (int i = 0; i < rows; ++i) {
        const TRow& r = g_rows[first + i];
        strncpy(lay[i].tl, r.title, 95); lay[i].tl[95] = 0;
        char dl[24];  // reserve room for the distance label so a long title never runs into it
        if (r.target >= 0 && g_havePC) _snprintf(dl, sizeof dl, r.route ? "EXIT %d m" : "%d m", (int)(r.tdist + 0.5f)); else _snprintf(dl, sizeof dl, "ELSEWHERE");
        dl[23] = 0;
        const float titleW = textW - TWidth(dl, r.target >= 0 ? 0.92f : 0.66f) - 6.0f * k;
        if (TWidth(lay[i].tl, 1.0f) > titleW) {
            size_t n = strlen(lay[i].tl);
            while (n > 1) {
                --n;
                char tmp[100];
                memcpy(tmp, lay[i].tl, n);
                strcpy(tmp + n, "...");
                if (TWidth(tmp, 1.0f) <= titleW) { strcpy(lay[i].tl, tmp); break; }
            }
        }
        char objText[420];
        if (r.isStep) _snprintf(objText, sizeof objText, "Step: %s", r.text ? r.text : "");
        else if (r.route) _snprintf(objText, sizeof objText, "Take the exit: %s. %s", r.exitText, r.text ? r.text : "");
        else _snprintf(objText, sizeof objText, "%s", r.text ? r.text : "");
        objText[419] = 0;
        lay[i].nOb = objText[0] ? WrapLines(objText, textW, 0.86f, lay[i].ob, (first + i == g_tracked) ? 6 : 3) : 0;  // the tracked quest shows its full text
        totalH += fl + lay[i].nOb * fl * 0.86f + gap + 2.0f * k;
    }
    totalH += fl * 0.8f + pad;

    float x0 = (float)w - W - 24.0f * k * g_cfg.trackerX, y0 = 24.0f * k * g_cfg.trackerY;
    x0 = floorf(x0); y0 = floorf(y0);
    const float x1 = x0 + W, y1 = y0 + totalH;
    const float bt = floorf(k * 1.5f < 1.0f ? 1.0f : k * 1.5f);

    HudBox((x0 + x1) * 0.5f, (y0 + y1) * 0.5f, W * 0.5f, totalH * 0.5f, 9.0f * k, bt * 1.4f, 0.92f);

    float y = y0 + pad;
    FText(x0 + pad, y, "QUESTS", 0.95f, C_MINT[0], C_MINT[1], C_MINT[2], 1.0f, bt);
    char cnt[32];
    int inArea = 0;
    for (int i = 0; i < g_rowCount; ++i) if (g_rows[i].obj >= 0) ++inArea;
    _snprintf(cnt, sizeof cnt, "%d ACTIVE  %d HERE", g_rowCount, inArea);
    cnt[31] = 0;
    float arrowsW = (maxScroll > 0) ? 34.0f * k : 0.0f;
    FText(x1 - pad - arrowsW - TWidth(cnt, 0.78f), y + fl * 0.10f, cnt, 0.78f, 0.60f, 0.78f, 0.74f, 1.0f, bt);
    if (maxScroll > 0) {  // scroll arrows (game-style tan triangles)
        float ax = x1 - pad - 8.0f * k, ay = y + fl * 0.5f, ts = 6.0f * k;
        GL_(Begin, glBegin)(GL_TRIANGLES);
        Col(0.60f, 0.62f, 0.50f, g_scroll > 0 ? 1.0f : 0.30f);
        Tri(ax - 13.0f * k, ay + ts * 0.7f, ax - 13.0f * k + 2 * ts, ay + ts * 0.7f, ax - 13.0f * k + ts, ay - ts * 0.7f);
        Col(0.60f, 0.62f, 0.50f, g_scroll < maxScroll ? 1.0f : 0.30f);
        Tri(ax + 1.0f * k, ay - ts * 0.7f, ax + 1.0f * k + 2 * ts, ay - ts * 0.7f, ax + 1.0f * k + ts, ay + ts * 0.7f);
        GL_(End, glEnd)();
        TrackerHit(ax - 16.0f * k, y, ax - 1.0f * k, y + fl, 2, 0);
        TrackerHit(ax - 1.0f * k, y, ax + 14.0f * k, y + fl, 3, 0);
    }
    y += fl * 0.95f;
    GL_(Begin, glBegin)(GL_QUADS);
    Col(C_BORDER_HI[0], C_BORDER_HI[1], C_BORDER_HI[2], 0.9f); V(x0 + pad, y); V(x1 - pad, y);
    Col(C_BORDER_HI[0], C_BORDER_HI[1], C_BORDER_HI[2], 0.0f); V(x1 - pad, y + bt); V(x0 + pad, y + bt);
    GL_(End, glEnd)();
    y += gap;

    for (int i = 0; i < rows; ++i) {
        const int ri = first + i;
        const TRow& r = g_rows[ri];
        float rowH = fl + lay[i].nOb * fl * 0.86f + 2.0f * k;
        bool sel = (ri == g_tracked);
        bool here = r.target >= 0;
        float dim = here ? 1.0f : 0.62f;
        if (sel) {
            GL_(Begin, glBegin)(GL_QUADS);
            Col(C_BORDER_HI[0], C_BORDER_HI[1], C_BORDER_HI[2], 0.28f); V(x0 + bt * 2, y - 3.0f * k); V(x1 - bt * 2, y - 3.0f * k);
            Col(C_BORDER_HI[0], C_BORDER_HI[1], C_BORDER_HI[2], 0.04f); V(x1 - bt * 2, y + rowH + 2.0f * k); V(x0 + bt * 2, y + rowH + 2.0f * k);
            Col(C_MINT[0], C_MINT[1], C_MINT[2], 1.0f); Quad(x0 + bt * 2, y - 3.0f * k, x0 + bt * 2 + 3.0f * k, y + rowH + 2.0f * k);
            GL_(End, glEnd)();
        }
        TrackerHit(x0 + bt * 2, y - 3.0f * k, x1 - bt * 2, y + rowH + 3.0f * k, 1, ri, r.plot);
        KotorIcon(x0 + pad + 11.0f * k, y + fl * 0.52f, 7.5f * k, r.icon, 0.4f, false);
        float tx = x0 + pad + 30.0f * k;
        float cr = sel ? 0.92f : 0.84f, cg = sel ? 1.0f : 0.90f, cb = sel ? 0.96f : 0.88f;
        FText(tx, y, lay[i].tl, 1.0f, cr * dim, cg * dim, cb * dim, 1.0f, bt);
        char d[24];
        if (here && g_havePC) _snprintf(d, sizeof d, r.route ? "EXIT %d m" : "%d m", (int)(r.tdist + 0.5f)); else _snprintf(d, sizeof d, "ELSEWHERE");
        d[23] = 0;
        float dsc = here ? 0.92f : 0.66f;
        FText(x1 - pad - TWidth(d, dsc), y + (here ? 0.0f : fl * 0.14f), d, dsc,
              here ? C_MINT[0] : 0.55f, here ? C_MINT[1] : 0.66f, here ? C_MINT[2] : 0.64f, 1.0f, bt);
        for (int j = 0; j < lay[i].nOb; ++j)
            FText(tx, y + fl + j * fl * 0.86f, lay[i].ob[j], 0.86f, 0.68f * dim + 0.05f, 0.78f * dim + 0.05f, 0.80f * dim + 0.05f, 0.95f, bt);
        y += rowH + gap;
    }
    const char* hint = "F6 NEXT   F7 HIDE   CLICK A QUEST TO TRACK IT";
    if (TWidth(hint, 0.7f) > W - 2 * pad) hint = "CLICK A QUEST TO TRACK IT";
    if (TWidth(hint, 0.7f) > W - 2 * pad) hint = "CLICK TO TRACK";
    FText(x0 + pad, y, hint, 0.7f, 0.50f, 0.64f, 0.62f, 0.9f, bt);
}

// ------------------------------------------------------------------ compass arrow ----
// A 2D arrow at the top centre of the screen, drawn as a tilted 3D object that turns to point at the tracked quest
// relative to where the camera is facing. Distance is printed underneath.
static void DrawCompass(int w, int h, float k) {
    if (!g_trackerOn || !g_cfg.arrow || !g_havePC || !g_camValid || g_rowCount == 0) return;
    EnsureFont(h);
    const TRow* tr = g_tracked >= 0 ? &g_rows[g_tracked] : nullptr;
    const float S = 30.0f * k;
    const float cx = floorf((float)w * 0.5f), cy = floorf(64.0f * k + 1.6f * S);
    // backing plate
    HudBox(cx, cy - 0.05f * S, 1.75f * S, 1.35f * S, 0.7f * S, 2.2f * k, 0.88f);

    bool have = tr && tr->target >= 0;
    char dist[32], name[96];
    name[0] = 0;
    if (have) {
        const ObjInfo& o = g_objs[tr->target];
        float dx = o.pos[0] - g_pcPos[0], dy = o.pos[1] - g_pcPos[1];
        float dl = sqrtf(dx * dx + dy * dy);
        _snprintf(dist, sizeof dist, tr->route ? "EXIT %d m" : "%d m", (int)(tr->tdist + 0.5f));
        strncpy(name, tr->title, 95); name[95] = 0;
        if (dl > 3.0f) {  // within ~3 m: arrived, no arrow
            const float* V3 = g_camV;
            float fx = -V3[2], fy = -V3[6], rx = V3[0], ry = V3[4];
            float ang = atan2f(dx * rx + dy * ry, dx * fx + dy * fy);  // 0 = straight ahead, + = to the right
            const float tilt = 58.0f * 3.14159265f / 180.0f, st = sinf(tilt), ct = cosf(tilt);
            float sa = sinf(ang), ca = cosf(ang);
            float bob = 0.06f * sinf(NowSec() * 3.2f);
            static const float P[7][2] = {{-0.62f, -0.17f}, {0.08f, -0.17f}, {0.08f, -0.44f}, {0.78f, 0.0f}, {0.08f, 0.44f}, {0.08f, 0.17f}, {-0.62f, 0.17f}};
            const float thick = 0.30f;
            float X[7], Y[7];
            for (int i = 0; i < 7; ++i) {
                X[i] = P[i][0] * sa + P[i][1] * ca;
                Y[i] = P[i][0] * ca - P[i][1] * sa;
            }
            float tx[7], ty[7], bx[7], by[7];
            for (int i = 0; i < 7; ++i) {
                tx[i] = cx + X[i] * S;
                ty[i] = cy - (Y[i] * st + (thick + bob) * ct) * S + 0.1f * S;
                bx[i] = cx + X[i] * S;
                by[i] = cy - (Y[i] * st + bob * ct) * S + 0.1f * S;
            }
            int order[7];
            float depth[7];
            for (int i = 0; i < 7; ++i) { int j = (i + 1) % 7; depth[i] = (Y[i] + Y[j]) * 0.5f; order[i] = i; }
            for (int i = 1; i < 7; ++i) { int a = order[i], j = i - 1; while (j >= 0 && depth[order[j]] < depth[a]) { order[j + 1] = order[j]; --j; } order[j + 1] = a; }
            GL_(Begin, glBegin)(GL_QUADS);
            for (int n = 0; n < 7; ++n) {
                int i = order[n], j = (i + 1) % 7;
                float ex = X[j] - X[i], ey = Y[j] - Y[i], el = sqrtf(ex * ex + ey * ey);
                float nx = ey / (el > 1e-4f ? el : 1.0f), ny = -ex / (el > 1e-4f ? el : 1.0f);
                float lit = 0.5f + 0.5f * (nx * 0.5f + ny * -0.6f);
                if (lit < 0) lit = 0;
                float sh = 0.28f + 0.55f * lit;
                Col(0.17f * sh * 1.6f, 0.62f * sh * 1.4f, 0.52f * sh * 1.4f, 1.0f); V(tx[i], ty[i]); V(tx[j], ty[j]);
                Col(0.05f * sh, 0.22f * sh, 0.19f * sh, 1.0f); V(bx[j], by[j]); V(bx[i], by[i]);
            }
            GL_(End, glEnd)();
            GL_(Begin, glBegin)(GL_QUADS);
            Col(0.40f, 0.86f, 0.76f, 1.0f); V(tx[0], ty[0]);
            Col(0.62f, 0.97f, 0.89f, 1.0f); V(tx[1], ty[1]); V(tx[5], ty[5]);
            Col(0.40f, 0.86f, 0.76f, 1.0f); V(tx[6], ty[6]);
            Col(0.62f, 0.97f, 0.89f, 1.0f); V(tx[2], ty[2]); V(tx[3], ty[3]);
            Col(0.78f, 1.0f, 0.94f, 1.0f); V(tx[3], ty[3]); V(tx[4], ty[4]);
            GL_(End, glEnd)();
            GL_(Begin, glBegin)(GL_QUADS);
            Col(0.85f, 1.0f, 0.96f, 0.95f);
            float lt = floorf(k < 1.0f ? 1.0f : k);
            for (int i = 0; i < 7; ++i) {
                int j = (i + 1) % 7;
                float ex = tx[j] - tx[i], ey = ty[j] - ty[i], el = sqrtf(ex * ex + ey * ey);
                if (el < 0.5f) continue;
                float nx = -ey / el * lt * 0.5f, ny = ex / el * lt * 0.5f;
                V(tx[i] + nx, ty[i] + ny); V(tx[j] + nx, ty[j] + ny); V(tx[j] - nx, ty[j] - ny); V(tx[i] - nx, ty[i] - ny);
            }
            GL_(End, glEnd)();
        } else {
            FText(cx - TWidth("HERE", 1.0f) * 0.5f, cy - FLine(1.0f) * 0.5f, "HERE", 1.0f, C_MINT[0], C_MINT[1], C_MINT[2], 1.0f, 1.0f);
        }
    } else {
        _snprintf(dist, sizeof dist, tr ? "OTHER AREA" : "NO OBJECTIVE");
        if (tr) { strncpy(name, tr->title, 95); name[95] = 0; }
        float qs = 0.95f;
        FText(cx - TWidth("?", qs) * 0.5f - 1.0f, cy - FLine(qs) * 0.5f, "?", qs, 0.55f, 0.66f, 0.64f, 1.0f, 1.0f);
    }
    dist[31] = 0;
    float ty0 = cy + 1.45f * S;
    FText(cx - TWidth(dist, 1.1f) * 0.5f, ty0, dist, 1.1f, C_MINT[0], C_MINT[1], C_MINT[2], 1.0f, floorf(k < 1.0f ? 1.0f : k));
    if (name[0]) {
        char nm[100];
        strncpy(nm, name, 99); nm[99] = 0;
        float maxw = (float)w * 0.6f;  // full quest name; only shortened if it would cover most of the screen
        size_t n = strlen(nm);
        if (TWidth(nm, 0.82f) > maxw) {
            while (n > 4) {
                --n;
                char tmp[104];
                memcpy(tmp, nm, n);
                strcpy(tmp + n, "...");
                if (TWidth(tmp, 0.82f) <= maxw) { strcpy(nm, tmp); break; }
            }
        }
        FText(cx - TWidth(nm, 0.82f) * 0.5f, ty0 + FLine(1.1f), nm, 0.82f, 0.74f, 0.86f, 0.82f, 0.95f, floorf(k < 1.0f ? 1.0f : k));
    }
}
