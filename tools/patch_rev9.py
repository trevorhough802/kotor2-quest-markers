import re
def sub(s, old, new, cnt=1):
    assert s.count(old) >= 1, old[:60]
    return s.replace(old, new, cnt)
p='proxy/quest_engine.inc'
s=open(p,encoding='utf-8').read()
s=sub(s,'key != "stage_text" && key != "source"','key != "source"')
s=sub(s,' && key != "label" && key != "_comment"',' && key != "_comment"')
s=sub(s,'    std::string id;\n};','    std::string id;\n    std::string title;             // quest display title (from the label)\n    std::string text;              // current objective text\n};')
s=sub(s,'            if (id) q.id = id->s;\n','''            if (id) q.id = id->s;
            if (const JV* lb = m.get("label")) {
                size_t cut = lb->s.rfind(" - ");
                q.title = (cut == std::string::npos) ? lb->s : lb->s.substr(0, cut);
            }
            if (const JV* tx = m.get("stage_text")) q.text = tx->s;
''')
s=sub(s,'struct IconRef { int obj; char icon; };','struct IconRef { int obj; char icon; const QMarker* m; };')
s=sub(s,'                g_icons[slot].icon = m.icon;\n','                g_icons[slot].icon = m.icon;\n                g_icons[slot].m = &m;\n')
s=sub(s,"                g_icons[slot].icon = '?';  //","                g_icons[slot].icon = '?';\n                g_icons[slot].m = &m;  //")
open(p,'w',encoding='utf-8').write(s)

p='proxy/proxy.cpp'
s=open(p,encoding='utf-8').read()
s=sub(s,'    bool showFlagged = false;','    bool arrow = true;            // 3D guide arrow towards the tracked objective\n    float trackerX = 1.0f, trackerY = 1.0f;  // tracker panel margin multipliers (24 px at 1080p)\n    int vkCycle = VK_F6, vkTracker = VK_F7;\n    bool showFlagged = false;')
s=sub(s,'    g_cfg.showFlagged = GetPrivateProfileIntA','''    g_cfg.arrow = GetPrivateProfileIntA("Tracker", "GuideArrow", 1, g_iniPath) != 0;
    GetPrivateProfileStringA("Tracker", "MarginX", "1.0", buf, sizeof buf, g_iniPath);
    g_cfg.trackerX = (float)atof(buf);
    GetPrivateProfileStringA("Tracker", "MarginY", "1.0", buf, sizeof buf, g_iniPath);
    g_cfg.trackerY = (float)atof(buf);
    g_cfg.vkCycle = GetPrivateProfileIntA("Hotkeys", "CycleObjective", VK_F6, g_iniPath);
    g_cfg.vkTracker = GetPrivateProfileIntA("Hotkeys", "ToggleTracker", VK_F7, g_iniPath);
    g_cfg.showFlagged = GetPrivateProfileIntA''')
s=sub(s,'static bool g_keyPrev[4] = {false, false, false, false};','static bool g_keyPrev[6] = {false, false, false, false, false, false};')
s=sub(s,'''    const int keys[4] = {g_cfg.vkToggle, g_cfg.vkReload, g_cfg.vkDebug, g_cfg.vkTrace};
    bool now[4];
    for (int i = 0; i < 4; ++i)''','''    const int keys[6] = {g_cfg.vkToggle, g_cfg.vkReload, g_cfg.vkDebug, g_cfg.vkTrace, g_cfg.vkCycle, g_cfg.vkTracker};
    bool now[6];
    for (int i = 0; i < 6; ++i)''')
s=sub(s,'    for (int i = 0; i < 4; ++i) g_keyPrev[i] = now[i];','    if (now[4] && !g_keyPrev[4]) g_cycleReq = true;\n    if (now[5] && !g_keyPrev[5]) { g_trackerOn = !g_trackerOn; Log("hotkey tracker: %d", g_trackerOn); }\n    for (int i = 0; i < 6; ++i) g_keyPrev[i] = now[i];')
s=sub(s,'        EvalQuests();\n    } else {\n        g_iconCount = 0;','        EvalQuests();\n        BuildRows();\n    } else {\n        g_iconCount = 0;\n        g_rowCount = 0;')
# replace DrawQuestIcons
a=s.index('// Quest icons above the heads of the objects EvalQuests() selected.')
b=s.index('// The real overlay pass.')
new='''#include "ui_draw.inc"

// Quest icons above the heads of the objects EvalQuests() selected. The icon floats a clear gap above the head.
static void DrawQuestIcons(int w, int h, float k) {
    if (!g_camValid || g_iconCount <= 0) return;
    float e[3];
    CamEye(e);
    const float maxd = g_cfg.maxDist;
    const float t = NowSec();
    for (int i = 0; i < g_iconCount; ++i) {
        const ObjInfo& o = g_objs[g_icons[i].obj];
        float dx = o.pos[0] - e[0], dy = o.pos[1] - e[1], dz = o.pos[2] - e[2];
        float d = sqrtf(dx * dx + dy * dy + dz * dz);
        if (d > maxd) continue;
        float zoff = (o.type == 5) ? o.head + 0.35f : 1.3f;
        float sx, sy;
        if (!WorldToScreen(o.pos[0], o.pos[1], o.pos[2] + zoff, w, h, &sx, &sy)) continue;
        float s = floorf(k * (11.0f + 8.0f * (1.0f - d / maxd)));  // nearer = larger
        float bob = sinf(t * 2.4f + (float)i) * 0.10f * s;
        float cy = sy - (1.75f * s + 5.0f * k) - bob;
        if (sx < -2 * s || cy < -2 * s || sx > (float)w + 2 * s || cy > (float)h + 2 * s) continue;
        float pulse = 0.75f + 0.25f * sinf(t * 3.1f + (float)i);
        OrnateIcon(floorf(sx), floorf(cy), s, g_icons[i].icon, pulse, true);
    }
}

'''
s=s[:a]+new+s[b:]
s=sub(s,'    DrawQuestIcons(w, h, k);\n','    DrawGuideArrow(w, h, k);\n    DrawQuestIcons(w, h, k);\n    DrawTracker(w, h, k);\n')
open(p,'w',encoding='utf-8').write(s)
