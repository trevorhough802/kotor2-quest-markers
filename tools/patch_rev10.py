def sub(s,o,n):
    assert s.count(o)==1,(s.count(o),o[:50]); return s.replace(o,n)
p='proxy/ui_draw.inc'
s=open(p,encoding='utf-8').read()
s=sub(s,'static bool g_fontFail = false;','static bool g_fontFail = false;\nstatic int g_fontWant = 21;          // wanted atlas px for the current screen; valid even when the build failed\nstatic int g_fontFailCount = 0;\nstatic unsigned long g_fontRetryFrame = 0;')
s=sub(s,'int cw = px + 8, chh = px + 12;','int cw = px + 8, chh = (int)((float)px * 1.32f) + 8;')
s=sub(s,'    int pbo = 0, align = 4;','    int pbo = 0, align = 4, rowLen = 0, skipPx = 0, skipRows = 0;')
s=sub(s,'    GL_(GetIntegerv, glGetIntegerv)(0x0CF5, &align);  // GL_UNPACK_ALIGNMENT','    GL_(GetIntegerv, glGetIntegerv)(0x0CF5, &align);  // GL_UNPACK_ALIGNMENT\n    GL_(GetIntegerv, glGetIntegerv)(0x0CF2, &rowLen);\n    GL_(GetIntegerv, glGetIntegerv)(0x0CF4, &skipPx);\n    GL_(GetIntegerv, glGetIntegerv)(0x0CF3, &skipRows);')
s=sub(s,'    GL_(PixelStorei, glPixelStorei)(0x0CF5, 1);\n','    GL_(PixelStorei, glPixelStorei)(0x0CF5, 1);\n    GL_(PixelStorei, glPixelStorei)(0x0CF2, 0);\n    GL_(PixelStorei, glPixelStorei)(0x0CF4, 0);\n    GL_(PixelStorei, glPixelStorei)(0x0CF3, 0);\n')
s=sub(s,'    GL_(PixelStorei, glPixelStorei)(0x0CF5, align);\n','    GL_(PixelStorei, glPixelStorei)(0x0CF5, align);\n    GL_(PixelStorei, glPixelStorei)(0x0CF2, rowLen);\n    GL_(PixelStorei, glPixelStorei)(0x0CF4, skipPx);\n    GL_(PixelStorei, glPixelStorei)(0x0CF3, skipRows);\n')
old=s[s.index('static bool EnsureFont(int h) {'):s.index('static float FWidth')]
new='''static bool EnsureFont(int h) {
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

'''
s=s.replace(old,new)
s=sub(s,'static float FLine(float sc) { return (float)g_fontPx * 1.32f * sc; }','static float FLine(float sc) { return (float)g_fontWant * 1.32f * sc; }')
s=s.replace('float px = floorf(sc * (float)g_fontPx / 7.0f);','float px = floorf(sc * (float)g_fontWant / 7.0f);')
s=sub(s,'TextWidth(s, floorf(sc * (float)g_fontPx / 7.0f < 1.0f ? 1.0f : sc * (float)g_fontPx / 7.0f))','TextWidth(s, floorf(sc * (float)g_fontWant / 7.0f < 1.0f ? 1.0f : sc * (float)g_fontWant / 7.0f))')
# stale texture when fail: FText check
s=sub(s,'    if (g_fontFail || !g_fontTex) {\n        float px','    if (g_fontFail || !g_fontTex || g_fontPx != g_fontWant) {\n        float px')
s=sub(s,'    if (g_fontFail || !g_fontTex) return TextWidth','    if (g_fontFail || !g_fontTex || g_fontPx != g_fontWant) return TextWidth')
# FWidth/FTextRaw use g_fontPx fine when atlas valid.
# visible tracked row + title truncation
s=sub(s,'    int rows = g_rowCount < maxRows ? g_rowCount : maxRows;\n','''    int rows = g_rowCount < maxRows ? g_rowCount : maxRows;
    if (g_tracked >= rows) { TRow t = g_rows[g_tracked]; g_rows[g_tracked] = g_rows[rows - 1]; g_rows[rows - 1] = t; g_tracked = rows - 1; }  // tracked row always visible
''')
s=sub(s,'        strncpy(lay[i].tl, title, 95); lay[i].tl[95] = 0;\n','''        strncpy(lay[i].tl, title, 95); lay[i].tl[95] = 0;
        if (TWidth(lay[i].tl, 1.0f) > textW) {  // clip long titles with an ellipsis
            size_t n = strlen(lay[i].tl);
            while (n > 1) {
                --n;
                char tmp[100];
                memcpy(tmp, lay[i].tl, n);
                strcpy(tmp + n, "...");
                if (TWidth(tmp, 1.0f) <= textW) { strcpy(lay[i].tl, tmp); break; }
            }
        }
''')
open(p,'w',encoding='utf-8').write(s)
