import sys

p = sys.argv[1]
s = open(p, encoding='utf-8').read()

# 1. loader thread -> exception-safe, path snapshot
a = s.index('static DWORD WINAPI LoadQuestsThread')
b = s.index('// --------------------------------------------------- game state snapshot')
new_loader = r'''static void LoadQuestsBody(const char* path) {
    LARGE_INTEGER t0, t1, fq;
    QueryPerformanceCounter(&t0);
    FILE* f = fopen(path, "rb");
    if (!f) { Log("quests: cannot open %s (no quest icons)", path); return; }
    fseek(f, 0, SEEK_END);
    long sz = ftell(f);
    fseek(f, 0, SEEK_SET);
    std::string buf;
    if (sz > 0 && sz < 200 * 1024 * 1024) { buf.resize((size_t)sz); if (fread(&buf[0], 1, (size_t)sz, f) != (size_t)sz) buf.clear(); }
    fclose(f);
    if (buf.empty()) { Log("quests: file empty or unreadable"); return; }
    JV* root = new JV();
    JParser jp;
    jp.p = buf.data();
    jp.e = buf.data() + buf.size();
    bool ok = jp.Value(root);
    if (!ok) {
        Log("quests: JSON parse error near byte %ld (keeping previous data)", (long)(jp.p - buf.data()));
        delete root;
        return;
    }
    QuestDB* db = new QuestDB();
    int nMod = 0, nMark = 0, nSkip = 0;
    bool compiled = CompileDB(*root, db, &nMod, &nMark, &nSkip);
    delete root;
    if (!compiled) { Log("quests: no 'modules' object in file (keeping previous data)"); delete db; return; }
    g_dbModules = nMod;
    g_dbMarkers = nMark;
    InterlockedExchangePointer((void* volatile*)&g_db, db);  // old db is intentionally leaked (render thread may still read it)
    QueryPerformanceCounter(&t1);
    QueryPerformanceFrequency(&fq);
    Log("quests: loaded %d markers in %d modules (%d skipped) from %s in %.0f ms", nMark, nMod, nSkip, path,
        1000.0 * (double)(t1.QuadPart - t0.QuadPart) / (double)fq.QuadPart);
}

static DWORD WINAPI LoadQuestsThread(LPVOID arg) {
    char* path = (char*)arg;
    try { LoadQuestsBody(path); }
    catch (...) { Log("quests: exception while loading (keeping previous data)"); }
    delete[] path;
    InterlockedExchange(&g_dbLoading, 0);
    return 0;
}

static void StartQuestLoad() {
    if (InterlockedCompareExchange(&g_dbLoading, 1, 0) != 0) { Log("quests: reload ignored, a load is already running"); return; }
    char* path = new char[MAX_PATH];  // snapshot: LoadConfig may rewrite g_questsPath while the thread runs
    memcpy(path, g_questsPath, MAX_PATH);
    HANDLE h = CreateThread(nullptr, 0, LoadQuestsThread, path, 0, nullptr);
    if (h) CloseHandle(h);
    else { delete[] path; InterlockedExchange(&g_dbLoading, 0); }
}

'''
s = s[:a] + new_loader + s[b:]

# 2. unknown operator -> -1
old = '''    if (s == ">") return OP_GT;
    return OP_GE;'''
assert old in s
s = s.replace(old, '''    if (s == ">") return OP_GT;
    if (s == ">=") return OP_GE;
    return -1;  // unknown operator: the marker is rejected rather than guessed''')
old = '''                        qc.op = OpFromStr(op->s);
                        qc.lo = (int)val->n;'''
assert old in s
s = s.replace(old, '''                        qc.op = OpFromStr(op->s);
                        if (qc.op < 0) { bad = true; break; }
                        qc.lo = (int)val->n;''')

# 3. open-ended '?' markers are flagged
old = '''            if (bad) { ++*nSkipped; continue; }
            out.push_back(std::move(q));'''
assert old in s
s = s.replace(old, '''            if (bad) { ++*nSkipped; continue; }
            if (q.icon == '?') {
                // A '?' marker with no upper journal bound would keep showing after its quest ends: needs review.
                bool bounded = false;
                for (const QCond& c : q.conds) if (c.kind == COND_JOURNAL && c.hi < 0x7FFFFFFF) bounded = true;
                if (!bounded) q.flagged = true;
            }
            out.push_back(std::move(q));''')

# 4. module lookup cache + dead filter
old = '''    auto it = db->find(Lower(g_modName));
    if (it == db->end()) return;
    for (QMarker& m : it->second) {'''
assert old in s
s = s.replace(old, '''    static QuestDB* cDb = nullptr;
    static char cMod[20] = {0};
    static std::vector<QMarker>* cVec = nullptr;
    if (cDb != db || strcmp(cMod, g_modName) != 0) {  // no per-frame string allocation: cache the module lookup
        cDb = db;
        memcpy(cMod, g_modName, sizeof cMod);
        auto it = db->find(Lower(g_modName));
        cVec = (it == db->end()) ? nullptr : &it->second;
    }
    if (!cVec) return;
    for (QMarker& m : *cVec) {''')
old = '''if (o.type != m.objType || o.isPC || !o.tag[0] || _stricmp(o.tag, m.tag.c_str())) continue;'''
assert old in s
s = s.replace(old, old + '''
            if (o.type == 5 && o.hp <= 0 && g_anyAliveHp) continue;  // dead creature (trusted only if hp reads look sane)''')
open(p, 'w', encoding='utf-8').write(s)
print('patched', p)
