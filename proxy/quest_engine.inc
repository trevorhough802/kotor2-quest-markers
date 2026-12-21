// quest_engine.inc - included by proxy.cpp after the object scanner.
// quests.json loader (background thread), read-only journal/global snapshots, marker evaluation.
// Never writes game memory. All game reads are SEH-guarded plain-C functions (no C++ objects inside __try).

// ---------------------------------------------------------------- minimal JSON ----
struct JV {
    enum T { Null, Bool, Num, Str, Arr, Obj } t = Null;
    double n = 0;
    bool b = false;
    std::string s;
    std::vector<JV> a;
    std::vector<std::pair<std::string, JV>> o;
    const JV* get(const char* k) const {
        for (const auto& p : o) if (p.first == k) return &p.second;
        return nullptr;
    }
};

struct JParser {
    const char* p;
    const char* e;
    bool err = false;
    int depth = 0;
    void ws() { while (p < e && (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r')) ++p; }
    static void PutUtf8(std::string& s, unsigned cp) {
        if (cp < 0x80) s += (char)cp;
        else if (cp < 0x800) { s += (char)(0xC0 | (cp >> 6)); s += (char)(0x80 | (cp & 0x3F)); }
        else { s += (char)(0xE0 | (cp >> 12)); s += (char)(0x80 | ((cp >> 6) & 0x3F)); s += (char)(0x80 | (cp & 0x3F)); }
    }
    bool Str(std::string* out) {  // *p == '"'
        ++p;
        while (p < e && *p != '"') {
            if (*p == '\\') {
                ++p;
                if (p >= e) { err = true; return false; }
                char c = *p++;
                switch (c) {
                    case 'n': if (out) *out += '\n'; break;
                    case 't': if (out) *out += '\t'; break;
                    case 'r': if (out) *out += '\r'; break;
                    case 'b': if (out) *out += '\b'; break;
                    case 'f': if (out) *out += '\f'; break;
                    case 'u': {
                        if (e - p < 4) { err = true; return false; }
                        unsigned cp = (unsigned)strtoul(std::string(p, 4).c_str(), nullptr, 16);
                        p += 4;
                        if (out) PutUtf8(*out, cp);
                        break;
                    }
                    default: if (out) *out += c; break;
                }
            } else {
                if (out) *out += *p;
                ++p;
            }
        }
        if (p >= e) { err = true; return false; }
        ++p;
        return true;
    }
    // Parses one value. out == nullptr: consume without storing.
    bool Value(JV* out) {
        ws();
        if (p >= e || ++depth > 40) { err = true; return false; }
        bool ok = true;
        char c = *p;
        if (c == '{') {
            ++p;
            if (out) out->t = JV::Obj;
            ws();
            if (p < e && *p == '}') { ++p; }
            else {
                for (;;) {
                    ws();
                    if (p >= e || *p != '"') { err = true; ok = false; break; }
                    std::string key;
                    if (!Str(&key)) { ok = false; break; }
                    ws();
                    if (p >= e || *p != ':') { err = true; ok = false; break; }
                    ++p;
                    // keys that are large and unused at runtime are consumed, not stored
                    bool keep = out && key != "source" && key != "notes" &&
                                key != "waypoints" && key != "_comment";
                    if (keep) {
                        out->o.emplace_back(key, JV());
                        if (!Value(&out->o.back().second)) { ok = false; break; }
                    } else if (!Value(nullptr)) { ok = false; break; }
                    ws();
                    if (p < e && *p == ',') { ++p; continue; }
                    if (p < e && *p == '}') { ++p; break; }
                    err = true; ok = false; break;
                }
            }
        } else if (c == '[') {
            ++p;
            if (out) out->t = JV::Arr;
            ws();
            if (p < e && *p == ']') { ++p; }
            else {
                for (;;) {
                    if (out) {
                        out->a.emplace_back();
                        if (!Value(&out->a.back())) { ok = false; break; }
                    } else if (!Value(nullptr)) { ok = false; break; }
                    ws();
                    if (p < e && *p == ',') { ++p; continue; }
                    if (p < e && *p == ']') { ++p; break; }
                    err = true; ok = false; break;
                }
            }
        } else if (c == '"') {
            if (out) out->t = JV::Str;
            ok = Str(out ? &out->s : nullptr);
        } else if (e - p >= 4 && !strncmp(p, "true", 4)) { p += 4; if (out) { out->t = JV::Bool; out->b = true; } }
        else if (e - p >= 5 && !strncmp(p, "false", 5)) { p += 5; if (out) { out->t = JV::Bool; out->b = false; } }
        else if (e - p >= 4 && !strncmp(p, "null", 4)) { p += 4; }
        else {
            char* endp = nullptr;
            double d = strtod(p, &endp);
            if (endp == p) { err = true; ok = false; }
            else { p = endp; if (out) { out->t = JV::Num; out->n = d; } }
        }
        --depth;
        return ok && !err;
    }
};

// ------------------------------------------------------------ compiled quest data ----
enum { COND_JOURNAL = 0, COND_GNUM = 1, COND_GBOOL = 2 };
enum { OP_EQ, OP_NE, OP_LT, OP_LE, OP_GT, OP_GE };
struct QCond {
    int kind = 0;
    std::string name;
    int op = OP_EQ;
    int lo = 0, hi = 0x7FFFFFFF;  // journal: [lo,hi]; gnum/gbool: lo = value
    int slotType = -1, slotIdx = -1;
    unsigned epoch = 0xFFFFFFFFu;
};
struct QMarker {
    char icon = '!';               // '!' available, '?' active/turn-in/objective
    unsigned char objType = 5;     // game object type byte to match (5 creature, 9 placeable, 10 door, 7 trigger, 12 waypoint)
    std::string tag;
    std::string quest;             // journal plot tag; '?' markers only apply once this quest is in the journal
    std::vector<QCond> conds;
    bool flagged = false;          // extractor 'review' list non-empty
    std::string id;
    bool step = false;             // hand-written sub-step: its text replaces the journal text in the tracker
    std::string title;             // quest display title (from the label)
    std::string text;              // current objective text
};
typedef std::unordered_map<std::string, std::vector<QMarker>> QuestDB;
// Journal (quest) definitions from global.jrl: display name and per-stage text/end flag.
struct JState { int id; bool end; std::string text; };
struct JQuest {
    std::string name;
    std::vector<JState> states;  // ascending by id
    const JState* StateFor(int st) const {  // exact id, else the greatest id below it
        const JState* best = nullptr;
        for (const JState& x : states) { if (x.id == st) return &x; if (x.id < st) best = &x; }
        return best;
    }
};
typedef std::unordered_map<std::string, JQuest> JournalDB;
static JournalDB* volatile g_jdb = nullptr;
// Area exits (doors / triggers that load another module), used to route the arrow to the right exit.
struct QTrans { std::string tag; unsigned char objType; std::string to; std::string text; };
typedef std::unordered_map<std::string, std::vector<QTrans>> TransDB;
static TransDB* volatile g_tdb = nullptr;
// Quest steps advanced by dialogs of script-spawned NPCs ("unbound" effects): no object to mark, but they tell which area
// the quest continues in. Used only to route the arrow to the right exit.
struct QUnb { std::string plot; int stage = 0; std::vector<QCond> gates; };
typedef std::unordered_map<std::string, std::vector<QUnb>> UnbDB;
static UnbDB* volatile g_udb = nullptr;

static int OpFromStr(const std::string& s);
// "('n', 'NAME', '==', 1)" style gate strings from the extractor. Returns 1 = condition stored, 0 = unknown (ignored).
static int ParseGate(const std::string& g, QCond* c) {
    std::vector<std::string> q;
    size_t i = 0, lastEnd = 0;
    while (i < g.size()) {
        if (g[i] == '\'') {
            size_t j = g.find('\'', i + 1);
            if (j == std::string::npos) break;
            q.push_back(g.substr(i + 1, j - i - 1));
            lastEnd = j + 1;
            i = j + 1;
        } else ++i;
    }
    if (q.empty()) return 0;
    std::string tail = g.substr(lastEnd);
    int val = 0;
    bool isTrue = tail.find("True") != std::string::npos;
    {
        size_t p = tail.find_first_of("-0123456789");
        if (p != std::string::npos) val = atoi(tail.c_str() + p);
    }
    if (q[0] == "n" && q.size() >= 3) {
        int op = OpFromStr(q[2]);
        if (op < 0) return 0;
        c->kind = COND_GNUM; c->name = q[1]; c->op = op; c->lo = val;
        return 1;
    }
    if (q[0] == "b" && q.size() >= 2) {
        c->kind = COND_GBOOL; c->name = q[1]; c->lo = isTrue ? 1 : 0;
        return 1;
    }
    if (q[0] == "j" && q.size() >= 3) {
        c->kind = COND_JOURNAL; c->name = q[1];
        const std::string& op = q[2];
        if (op == "<") c->hi = val - 1; else if (op == "<=") c->hi = val;
        else if (op == ">") c->lo = val + 1; else if (op == ">=") c->lo = val;
        else if (op == "==") { c->lo = val; c->hi = val; }
        else return 0;
        return 1;
    }
    return 0;
}
static QuestDB* volatile g_db = nullptr;     // published once built; old versions are leaked on reload (small)
static volatile LONG g_dbLoading = 0;
static int g_dbModules = 0, g_dbMarkers = 0;

static std::string Lower(std::string s) { for (char& c : s) c = (char)tolower((unsigned char)c); return s; }

static int OpFromStr(const std::string& s) {
    if (s == "==") return OP_EQ;
    if (s == "!=") return OP_NE;
    if (s == "<") return OP_LT;
    if (s == "<=") return OP_LE;
    if (s == ">") return OP_GT;
    if (s == ">=") return OP_GE;
    return -1;  // unknown operator: the marker is rejected rather than guessed
}

static bool CompileDB(const JV& root, QuestDB* db, int* nMod, int* nMark, int* nSkipped) {
    const JV* mods = root.get("modules");
    if (!mods || mods->t != JV::Obj) return false;
    for (const auto& mp : mods->o) {
        const JV* ms = mp.second.get("markers");
        if (!ms || ms->t != JV::Arr) continue;
        std::vector<QMarker>& out = (*db)[Lower(mp.first)];
        ++*nMod;
        for (const JV& m : ms->a) {
            const JV* tgt = m.get("target");
            const JV* ty = m.get("type");
            if (!tgt || !ty) { ++*nSkipped; continue; }
            const JV* kind = tgt->get("kind");
            const JV* tag = tgt->get("tag");
            if (!kind || !tag || tag->s.empty()) { ++*nSkipped; continue; }
            QMarker q;
            if (kind->s == "npc") q.objType = 5;
            else if (kind->s == "placeable") q.objType = 9;
            else if (kind->s == "door") q.objType = 10;
            else if (kind->s == "trigger") q.objType = 7;
            else if (kind->s == "waypoint") q.objType = 12;
            else { ++*nSkipped; continue; }  // transitions etc.: not world objects handled here
            q.icon = (ty->s == "available") ? '!' : '?';
            q.tag = tag->s;
            const JV* rv = m.get("review");
            q.flagged = rv && rv->t == JV::Arr && !rv->a.empty();
            const JV* id = m.get("id");
            if (id) q.id = id->s;
            if (const JV* lb = m.get("label")) {
                size_t cut = lb->s.rfind(" - ");
                q.title = (cut == std::string::npos) ? lb->s : lb->s.substr(0, cut);
            }
            if (const JV* tx = m.get("stage_text")) q.text = tx->s;
            if (const JV* sp = m.get("step")) q.step = (sp->t == JV::Bool && sp->b);
            if (const JV* qu = m.get("quest")) q.quest = qu->s;
            const JV* cs = m.get("conditions");
            bool bad = false;
            if (cs && cs->t == JV::Arr) {
                for (const JV& c : cs->a) {
                    QCond qc;
                    if (const JV* j = c.get("journal")) {
                        qc.kind = COND_JOURNAL;
                        const JV* plot = j->get("plot");
                        if (!plot) { bad = true; break; }
                        qc.name = plot->s;
                        if (const JV* v = j->get("min_stage")) qc.lo = (int)v->n;
                        if (const JV* v = j->get("max_stage")) qc.hi = (int)v->n;
                    } else if (const JV* g = c.get("global_number")) {
                        qc.kind = COND_GNUM;
                        const JV* nm = g->get("name");
                        const JV* op = g->get("op");
                        const JV* val = g->get("value");
                        if (!nm || !op || !val) { bad = true; break; }
                        qc.name = nm->s;
                        qc.op = OpFromStr(op->s);
                        if (qc.op < 0) { bad = true; break; }
                        qc.lo = (int)val->n;
                    } else if (const JV* g = c.get("global_bool")) {
                        qc.kind = COND_GBOOL;
                        const JV* nm = g->get("name");
                        const JV* val = g->get("value");
                        if (!nm || !val) { bad = true; break; }
                        qc.name = nm->s;
                        qc.lo = (val->t == JV::Bool) ? (val->b ? 1 : 0) : ((int)val->n != 0);
                    } else { bad = true; break; }
                    q.conds.push_back(std::move(qc));
                }
            }
            if (bad) { ++*nSkipped; continue; }
            if (q.icon == '?') {
                // A '?' marker with no upper journal bound would keep showing after its quest ends: needs review.
                bool bounded = false;
                for (const QCond& c : q.conds) if (c.kind == COND_JOURNAL && c.hi < 0x7FFFFFFF) bounded = true;
                if (!bounded) q.flagged = true;
            }
            out.push_back(std::move(q));
            ++*nMark;
        }
    }
    return true;
}

static void LoadQuestsBody(const char* path) {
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
    const JV* root_journal = root->get("journal");
    if (!compiled) { Log("quests: no 'modules' object in file (keeping previous data)"); delete db; delete root; return; }
    g_dbModules = nMod;
    g_dbMarkers = nMark;
    {
        TransDB* tdb = new TransDB();
        if (const JV* mods = root->get("modules"))
            for (const auto& mp : mods->o) {
                std::vector<QTrans>& out = (*tdb)[Lower(mp.first)];
                if (const JV* ue = mp.second.get("unbound_effects"))
                    if (ue->t == JV::Arr)
                        for (const JV& e : ue->a) {
                            const JV* kind = e.get("kind"); const JV* modv = e.get("module");
                            if (!kind || kind->s != "start_module" || !modv || modv->s.empty()) continue;
                            QTrans q;
                            q.objType = 0;  // script-driven area change: cannot be pointed at
                            q.to = Lower(modv->s);
                            out.push_back(std::move(q));
                        }
                const JV* ts = mp.second.get("transitions");
                if (!ts || ts->t != JV::Arr) continue;
                for (const JV& t : ts->a) {
                    const JV* kind = t.get("kind"); const JV* tag = t.get("tag"); const JV* to = t.get("to_module");
                    if (!kind || !tag || !to || tag->s.empty() || to->s.empty()) continue;
                    QTrans q;
                    q.objType = (kind->s == "door") ? 10 : (kind->s == "trigger") ? 7 : (kind->s == "placeable") ? 9 : 0;
                    if (!q.objType) continue;
                    q.tag = tag->s;
                    q.to = Lower(to->s);
                    if (const JV* dt = t.get("dest_text")) q.text = dt->s;
                    out.push_back(std::move(q));
                }
            }
        InterlockedExchangePointer((void* volatile*)&g_tdb, tdb);
    }
    {
        UnbDB* udb = new UnbDB();
        int nUnb = 0;
        if (const JV* mods = root->get("modules"))
            for (const auto& mp : mods->o) {
                const JV* us = mp.second.get("unbound_effects");
                if (!us || us->t != JV::Arr) continue;
                std::vector<QUnb>& out = (*udb)[Lower(mp.first)];
                for (const JV& u : us->a) {
                    const JV* kind = u.get("kind"); const JV* plot = u.get("plot"); const JV* stage = u.get("stage");
                    const JV* origin = u.get("origin");
                    if (!kind || kind->s != "journal_add" || !plot || !stage || plot->s.empty()) continue;
                    if (!origin || origin->s.compare(0, 36, "dialog not attached to a placed obje") != 0) continue;
                    QUnb q;
                    q.plot = plot->s;
                    q.stage = (int)stage->n;
                    if (const JV* gs = u.get("gate"))
                        if (gs->t == JV::Arr)
                            for (const JV& gv : gs->a) { QCond qc; if (ParseGate(gv.s, &qc) == 1) q.gates.push_back(std::move(qc)); }
                    out.push_back(std::move(q));
                    ++nUnb;
                }
            }
        InterlockedExchangePointer((void* volatile*)&g_udb, udb);
        Log("quests: %d script-spawned dialog steps indexed for exit routing", nUnb);
    }
    if (const JV* jr = root_journal) {
        JournalDB* jdb = new JournalDB();
        for (const auto& kv : jr->o) {
            JQuest q;
            if (const JV* nm = kv.second.get("name")) q.name = nm->s;
            if (const JV* sts = kv.second.get("states"))
                for (const auto& sp : sts->o) {
                    JState js;
                    js.id = atoi(sp.first.c_str());
                    const JV* en = sp.second.get("end");
                    js.end = en && en->t == JV::Bool && en->b;
                    if (const JV* tx = sp.second.get("text")) js.text = tx->s;
                    q.states.push_back(std::move(js));
                }
            for (size_t a = 1; a < q.states.size(); ++a)  // keep ascending order
                for (size_t b = a; b > 0 && q.states[b - 1].id > q.states[b].id; --b) std::swap(q.states[b - 1], q.states[b]);
            (*jdb)[Lower(kv.first)] = std::move(q);
        }
        InterlockedExchangePointer((void* volatile*)&g_jdb, jdb);
    }
    delete root;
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

// --------------------------------------------------- game state snapshot (read-only) ----
struct JEnt { char plot[40]; int state; };
static JEnt g_jr[400];
static int g_jrCount = 0;
static unsigned char g_gvBool[0x72];
static unsigned char g_gvNum[1000];
static char g_gvName[0x93D][24];
static unsigned short g_gvInfo[0x93D];
static bool g_gvHave = false;
static unsigned g_gvEpoch = 0;
static int g_stateOk = 0;  // 1 = last snapshot succeeded

static void ReadStateImpl(bool refreshNames) {
    g_stateOk = 0;
    unsigned g = RD32(0xA1B4A4);
    if (!g) return;
    unsigned srv = RD32(g + 8);
    unsigned si = srv ? RD32(srv + 4) : 0;
    if (!si) return;
    // journal
    g_jrCount = 0;
    unsigned host = si + 0x1F0B4;
    unsigned list = RD32(host + 0x1B0);
    if (list) {
        unsigned entries = RD32(list);
        int cnt = (int)RD32(list + 4);
        if (entries && cnt > 0 && cnt <= 2000) {
            if (cnt > 400) cnt = 400;
            for (int i = 0; i < cnt; ++i) {
                unsigned e = entries + (unsigned)i * 0x3C;
                unsigned s = RD32(e + 0x18), len = RD32(e + 0x1C);
                JEnt& j = g_jr[g_jrCount];
                j.plot[0] = 0;
                if (s && len > 1 && len < 64) {
                    unsigned c = len - 1 > 39 ? 39 : len - 1;
                    memcpy(j.plot, (void*)s, c);
                    j.plot[c] = 0;
                }
                j.state = (int)RD32(e + 0x20);
                if (j.plot[0]) ++g_jrCount;
            }
        }
    }
    // global variables
    unsigned gv = si + 0x100FC;
    memcpy(g_gvBool, (void*)(gv + 0xDDB8), sizeof g_gvBool);
    memcpy(g_gvNum, (void*)(gv + 0xDE29), sizeof g_gvNum);
    if (refreshNames || !g_gvHave) {
        bool changed = !g_gvHave;
        for (unsigned i = 0; i < 0x93D; ++i) {
            unsigned p = gv + i * 0x18;
            char nm[24];
            memcpy(nm, (void*)p, 0x16);
            nm[0x16] = 0;
            unsigned short info = *(volatile unsigned short*)(p + 0x16);
            if (!changed && (info != g_gvInfo[i] || memcmp(nm, g_gvName[i], 0x17) != 0)) changed = true;
            memcpy(g_gvName[i], nm, 0x17);
            g_gvInfo[i] = info;
        }
        g_gvHave = true;
        if (changed) ++g_gvEpoch;  // cached condition slots stay valid unless the table actually changed
    }
    g_stateOk = 1;
}

static void ReadState(bool refreshNames) {
    static int consecFaults = 0;
    if (!g_objUsable || consecFaults >= 300) return;
    __try { ReadStateImpl(refreshNames); consecFaults = 0; }
    __except (EXCEPTION_EXECUTE_HANDLER) {
        g_stateOk = 0;
        g_jrCount = 0;
        g_gvHave = false;  // a half-copied name table must not be trusted; re-read on the next frame
        if (++consecFaults == 1) Log("state reader: access fault (will retry)");
        if (consecFaults == 300) Log("state reader: 300 consecutive faulting frames, disabled");
    }
}

static int JournalState(const char* plot) {
    int st = 0;
    for (int i = 0; i < g_jrCount; ++i)
        if (!_stricmp(g_jr[i].plot, plot)) st = g_jr[i].state;
    return st;
}

static void ResolveCond(QCond& c) {
    c.epoch = g_gvEpoch;
    c.slotType = -1;
    c.slotIdx = -1;
    if (!g_gvHave) return;
    for (unsigned i = 0; i < 0x93D; ++i) {
        if (!g_gvName[i][0]) continue;
        if (!_stricmp(g_gvName[i], c.name.c_str())) {
            c.slotType = g_gvInfo[i] >> 14;
            c.slotIdx = g_gvInfo[i] & 0x3FFF;
            return;
        }
    }
}

static bool CmpOp(int v, int op, int ref) {
    switch (op) {
        case OP_EQ: return v == ref;
        case OP_NE: return v != ref;
        case OP_LT: return v < ref;
        case OP_LE: return v <= ref;
        case OP_GT: return v > ref;
        default: return v >= ref;
    }
}

static bool CondHolds(QCond& c) {
    if (c.kind == COND_JOURNAL) {
        int st = JournalState(c.name.c_str());
        return st >= c.lo && st <= c.hi;
    }
    if (c.epoch != g_gvEpoch) ResolveCond(c);
    int v = 0;  // unknown variable reads as 0 / false, as the game does for unset values
    if (c.kind == COND_GBOOL) {
        if (c.slotType == 0 && c.slotIdx >= 0 && c.slotIdx < 904) v = (g_gvBool[c.slotIdx >> 3] >> (7 - (c.slotIdx & 7))) & 1;
        return v == c.lo;
    }
    if (c.slotType == 1 && c.slotIdx >= 0 && c.slotIdx < 1000) v = g_gvNum[c.slotIdx];
    return CmpOp(v, c.op, c.lo);
}

// ------------------------------------------------------------------ evaluation ----
struct IconRef { int obj; char icon; const QMarker* m; };
static IconRef g_icons[256];
static int g_iconCount = 0;
struct TrkRef { int obj; const QMarker* m; };
static TrkRef g_trk[512];   // every (object, marker) pair that currently passes, for the tracker (several quests may share an NPC)
static int g_trkCount = 0;
static int g_shownMarkers = 0, g_moduleMarkers = 0;
static std::vector<QMarker>* g_curVec = nullptr;

static void EvalQuests() {
    g_iconCount = 0;
    g_trkCount = 0;
    g_shownMarkers = 0;
    g_moduleMarkers = 0;
    QuestDB* db = g_db;
    if (!db || g_scanState != 1 || g_uiMenu || g_uiConv || !g_modName[0] || !g_stateOk) return;
    static QuestDB* cDb = nullptr;
    static char cMod[20] = {0};
    std::vector<QMarker>*& cVec = g_curVec;
    if (cDb != db || strcmp(cMod, g_modName) != 0) {  // no per-frame string allocation: cache the module lookup
        cDb = db;
        memcpy(cMod, g_modName, sizeof cMod);
        auto it = db->find(Lower(g_modName));
        cVec = (it == db->end()) ? nullptr : &it->second;
    }
    if (!cVec) return;
    for (QMarker& m : *cVec) {
        ++g_moduleMarkers;
        if (m.flagged && !g_cfg.showFlagged) continue;
        if (m.icon == '?' && !m.quest.empty()) {
            int jst = JournalState(m.quest.c_str());
            if (jst < 1) continue;  // quest not started yet
            if (g_jdb) {
                auto jt = g_jdb->find(Lower(m.quest));
                if (jt != g_jdb->end()) { const JState* cs = jt->second.StateFor(jst); if (cs && cs->end) continue; }  // finished quest
            }
        }
        bool ok = true;
        for (QCond& c : m.conds)
            if (!CondHolds(c)) { ok = false; break; }
        if (!ok) continue;
        ++g_shownMarkers;
        for (int i = 0; i < g_objCount; ++i) {
            const ObjInfo& o = g_objs[i];
            if (o.type != m.objType || o.isPC || !o.tag[0] || _stricmp(o.tag, m.tag.c_str())) continue;
            if (o.type == 5 && o.hp <= 0 && g_anyAliveHp) continue;  // dead creature (trusted only if hp reads look sane)
            if (g_trkCount < 512) { g_trk[g_trkCount].obj = i; g_trk[g_trkCount].m = &m; ++g_trkCount; }
            int slot = -1;
            for (int k = 0; k < g_iconCount; ++k)
                if (g_icons[k].obj == i) { slot = k; break; }
            if (slot < 0) {
                if (g_iconCount >= 256) continue;
                slot = g_iconCount++;
                g_icons[slot].obj = i;
                g_icons[slot].icon = m.icon;
                g_icons[slot].m = &m;
            } else if (m.icon == '?') {
                g_icons[slot].icon = '?';
                g_icons[slot].m = &m;  // a turn-in/active marker wins over an available one on the same object
            }
        }
    }
}

// Diagnostic dump (heartbeat thread, log only): journal contents and the globals the current module's markers test.
static void DumpQuestState() {
    static int lastSig = -1; static char lastMod[20] = {0};
    int sig = g_jrCount * 31 + (g_stateOk ? 1 : 0);
    for (int i = 0; i < g_jrCount; ++i) sig = sig * 131 + g_jr[i].state + (int)g_jr[i].plot[0];
    if (sig == lastSig && !strcmp(lastMod, g_modName)) return;
    lastSig = sig; memcpy(lastMod, g_modName, sizeof lastMod);
    Log("state: ok=%d gvHave=%d journal=%d", g_stateOk, g_gvHave ? 1 : 0, g_jrCount);
    std::string js;
    for (int i = 0; i < g_jrCount && i < 80; ++i) { char b[64]; _snprintf(b, sizeof b, "%s=%d ", g_jr[i].plot, g_jr[i].state); js += b; }
    Log("journal: %s", js.c_str());
    std::vector<QMarker>* v = g_curVec;
    if (!v) { Log("curvec: none for module '%s'", g_modName); return; }
    std::string gs;
    for (QMarker& m : *v) for (QCond& c : m.conds) if (c.kind != COND_JOURNAL) {
        int v2 = -1;
        if (c.slotType == 1 && c.slotIdx >= 0 && c.slotIdx < 1000) v2 = g_gvNum[c.slotIdx];
        else if (c.slotType == 0 && c.slotIdx >= 0 && c.slotIdx < 904) v2 = (g_gvBool[c.slotIdx >> 3] >> (7 - (c.slotIdx & 7))) & 1;
        char b[96]; _snprintf(b, sizeof b, "%s[t%d i%d]=%d ", c.name.c_str(), c.slotType, c.slotIdx, v2); gs += b;
        if (gs.size() > 1800) break;
    }
    Log("globals: %s", gs.c_str());
}

// Is this '?' marker currently live (quest in the journal, not finished, all conditions hold)? Used for area routing.
static bool MarkerLive(QMarker& m) {
    if (m.icon != '?' || m.quest.empty()) return false;
    if (m.flagged && !g_cfg.showFlagged) return false;
    int jst = JournalState(m.quest.c_str());
    if (jst < 1) return false;
    if (g_jdb) {
        auto jt = g_jdb->find(Lower(m.quest));
        if (jt != g_jdb->end()) { const JState* cs = jt->second.StateFor(jst); if (cs && cs->end) return false; }
    }
    for (QCond& c : m.conds) if (!CondHolds(c)) return false;
    return true;
}

// Which exit of the current area leads towards the module where `plot` continues? Breadth-first over area exits.
static bool FindRouteExit(const char* plot, std::string* tag, unsigned char* type, std::string* text) {
    QuestDB* db = g_db;
    TransDB* tdb = g_tdb;
    if (!db || !tdb || !g_modName[0]) return false;
    std::string cur = Lower(g_modName);
    std::vector<std::string> dest;
    for (auto& kv : *db) {
        if (kv.first == cur) continue;
        for (QMarker& m : kv.second)
            if (!_stricmp(m.quest.c_str(), plot) && MarkerLive(m)) { dest.push_back(kv.first); break; }
    }
    if (UnbDB* udb = g_udb) {
        for (auto& kv : *udb) {
            if (kv.first == cur) continue;
            bool already = false;
            for (const std::string& d : dest) if (d == kv.first) { already = true; break; }
            if (already) continue;
            for (QUnb& u : kv.second) {
                if (_stricmp(u.plot.c_str(), plot)) continue;
                int jst = JournalState(plot);
                if (jst < 1 || jst >= u.stage) continue;
                if (g_jdb) {
                    auto jt = g_jdb->find(Lower(plot));
                    if (jt != g_jdb->end()) { const JState* cs = jt->second.StateFor(jst); if (cs && cs->end) continue; }
                }
                bool ok = true;
                for (QCond& c : u.gates) if (!CondHolds(c)) { ok = false; break; }
                if (ok) { dest.push_back(kv.first); break; }
            }
        }
    }
    if (dest.empty()) return false;
    struct Node { std::string mod; int hop; };  // hop = index of the first transition taken from the current module
    std::vector<Node> queue;
    std::vector<std::string> seen;
    queue.push_back({cur, -1});
    seen.push_back(cur);
    for (size_t qi = 0; qi < queue.size() && qi < 400; ++qi) {
        Node n = queue[qi];
        if (n.hop >= 0) for (const std::string& d : dest) if (d == n.mod) {
            const QTrans& t = (*tdb)[cur][(size_t)n.hop];
            *tag = t.tag; *type = t.objType; *text = t.text.empty() ? t.to : t.text;
            return true;
        }
        auto it = tdb->find(n.mod);
        if (it == tdb->end()) continue;
        for (size_t ti = 0; ti < it->second.size(); ++ti) {
            const std::string& to = it->second[ti].to;
            bool dup = false;
            for (const std::string& sname : seen) if (sname == to) { dup = true; break; }
            if (dup) continue;
            if (n.hop < 0 && it->second[ti].objType == 0) continue;  // the first step out of this area must be a real exit
            seen.push_back(to);
            queue.push_back({to, n.hop >= 0 ? n.hop : (int)ti});
        }
    }
    return false;
}
