#!/usr/bin/env python
"""
extract_quests.py - KOTOR II (Aspyr/Steam) quest-marker data extractor.  READ-ONLY.

Reads the installed game files with pykotor and writes data/quests.json plus
QUEST_REPORT.md.  Never writes inside the game folder.

Resource precedence (as requested): Override folder, then Steam Workshop
content for appid 208580 (if present), then Modules (<m>.mod, else <m>.rim +
<m>_s.rim + <m>_dlg.erf), then BIF archives through chitin.key.

Usage:
  .venv/Scripts/python.exe tools/extract_quests.py [--modules 203tel,204tel,209tel]
        [--game DIR] [--out data/quests.json] [--report QUEST_REPORT.md] [-v]
"""
import argparse
import heapq
import json
import os
import re
import struct
import sys
import time
from collections import defaultdict, OrderedDict

from pykotor.resource.formats.key import read_key
from pykotor.resource.formats.rim import read_rim
from pykotor.resource.formats.erf import read_erf
from pykotor.resource.formats.bif import read_bif
from pykotor.resource.formats.gff import read_gff
from pykotor.resource.formats.tlk import read_tlk
from pykotor.common import scriptdefs

# pykotor's ResRef rejects some junk values (e.g. a lone backslash) that the real engine tolerates and that
# exist in shipped dialogs; make parsing lenient (in-process only).
from pykotor.common.misc import ResRef as _ResRef


def _lenient_set_data(self, text):
    self._value = str(text).strip()[:16]


_ResRef.set_data = _lenient_set_data

DEFAULT_GAME = r"C:/program files (x86)/steam/steamapps/common/Knights of the Old Republic II"
WORKSHOP = r"C:/program files (x86)/steam/steamapps/workshop/content/208580"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# --------------------------------------------------------------------------
# Resource resolver
# --------------------------------------------------------------------------


class Resolver:
    def __init__(self, game, workshop=WORKSHOP):
        self.game = game
        self.stats = defaultdict(int)  # provenance counters
        self.override = {}
        self.workshop = {}
        self.workshop_present = os.path.isdir(workshop)
        od = None
        for n in ("Override", "override"):
            if os.path.isdir(os.path.join(game, n)):
                od = os.path.join(game, n)
                break
        if od:
            for fn in os.listdir(od):  # engine reads Override flat
                b, e = os.path.splitext(fn)
                self.override[(b.lower(), e[1:].lower())] = os.path.join(od, fn)
        if self.workshop_present:
            for dp, _dn, fns in os.walk(workshop):
                for fn in fns:
                    b, e = os.path.splitext(fn)
                    self.workshop.setdefault((b.lower(), e[1:].lower()), os.path.join(dp, fn))
        self.key = read_key(os.path.join(game, "chitin.key"))
        self.bif_index = {}
        for ke in self.key.key_entries:
            self.bif_index[(str(ke.resref).lower(), ke.restype.extension.lower())] = (ke.bif_index, ke.res_index)
        self.bif_cache = {}
        self.modcache = {}
        self.tlk = read_tlk(os.path.join(game, "dialog.tlk"))

    # -- module containers --------------------------------------------------
    def module_files(self, mod):
        if mod in self.modcache:
            return self.modcache[mod]
        md = os.path.join(self.game, "Modules")
        names = {f.lower(): f for f in os.listdir(md)}
        out = {}
        used = []

        def load(fn, reader):
            a = reader(os.path.join(md, fn))
            used.append(fn)
            for r in a:
                out[(str(r.resref).lower(), r.restype.extension.lower())] = r.data

        m = mod.lower()
        if m + ".mod" in names:
            load(names[m + ".mod"], read_erf)
        else:
            if m + ".rim" in names:
                load(names[m + ".rim"], read_rim)
            if m + "_s.rim" in names:
                load(names[m + "_s.rim"], read_rim)
            if m + "_dlg.erf" in names:
                load(names[m + "_dlg.erf"], read_erf)
        self.modcache[mod] = (out, used)
        return out, used

    def _bif(self, idx):
        if idx not in self.bif_cache:
            fn = self.key.bif_entries[idx].filename
            self.bif_cache[idx] = list(read_bif(os.path.join(self.game, fn)))
        return self.bif_cache[idx]

    def get(self, resref, ext, mod=None):
        k = (resref.lower(), ext.lower())
        if k in self.override:
            self.stats["override"] += 1
            with open(self.override[k], "rb") as f:
                return f.read(), "override"
        if k in self.workshop:
            self.stats["workshop"] += 1
            with open(self.workshop[k], "rb") as f:
                return f.read(), "workshop"
        if mod:
            mf, _ = self.module_files(mod)
            if k in mf:
                self.stats["module"] += 1
                return mf[k], "module"
        if k in self.bif_index:
            bi, ri = self.bif_index[k]
            lst = self._bif(bi)
            if ri < len(lst) and lst[ri].restype.extension.lower() == k[1]:
                self.stats["bif"] += 1
                return lst[ri].data, "bif"
        return None, None

    def loc(self, ls):
        """LocalizedString -> text"""
        if ls is None:
            return ""
        try:
            if ls.stringref is not None and ls.stringref >= 0:
                return self.tlk[ls.stringref].text
        except Exception:
            pass
        try:
            from pykotor.common.language import Language, Gender
            t = ls.get(Language.ENGLISH, Gender.MALE)
            return t or ""
        except Exception:
            return ""

    def strref(self, n):
        try:
            if n is not None and n >= 0:
                return self.tlk[n].text
        except Exception:
            pass
        return ""


# --------------------------------------------------------------------------
# GFF helpers
# --------------------------------------------------------------------------


def gfields(struct):
    d = {}
    for lab, _t, v in struct:
        d[lab] = v
    return d


def gread(data):
    return read_gff(data).root


def s(v):
    return "" if v is None else str(v)


# --------------------------------------------------------------------------
# NCS scanner
# --------------------------------------------------------------------------
FN = scriptdefs.TSL_FUNCTIONS
FNAME = {i: f.name for i, f in enumerate(FN)}
FID = {f.name: i for i, f in enumerate(FN)}
CMP = {0x0B: "==", 0x0C: "!=", 0x0D: ">=", 0x0E: ">", 0x0F: "<", 0x10: "<="}
FLIP = {"==": "==", "!=": "!=", ">=": "<=", ">": "<", "<": ">", "<=": ">="}
BENIGN = {"GetPCSpeaker", "GetFirstPC", "GetLastSpeaker", "GetEnteringObject", "GetExitingObject"}
KNOWN = {"AddJournalQuestEntry", "RemoveJournalQuestEntry", "GetJournalEntry", "GetGlobalBoolean",
         "SetGlobalBoolean", "GetGlobalNumber", "SetGlobalNumber", "GetGlobalString", "SetGlobalString",
         "ExecuteScript", "ActionStartConversation", "BeginConversation", "StartNewModule"}


def disasm(data):
    if data[:8] != b"NCS V1.0" or data[8] != 0x42:
        raise ValueError("not NCS")
    end = min(len(data), struct.unpack(">I", data[9:13])[0])
    pos = 13
    ins = []
    while pos < end:
        off = pos
        op, q = data[pos], data[pos + 1]
        pos += 2
        arg = None
        if op in (0x01, 0x03, 0x26, 0x27):
            arg = struct.unpack(">iH", data[pos:pos + 6]); pos += 6
        elif op == 0x04:
            if q == 0x03:
                arg = struct.unpack(">i", data[pos:pos + 4])[0]; pos += 4
            elif q == 0x04:
                arg = struct.unpack(">f", data[pos:pos + 4])[0]; pos += 4
            elif q == 0x05:
                n = struct.unpack(">H", data[pos:pos + 2])[0]; pos += 2
                arg = data[pos:pos + n].decode("latin-1"); pos += n
            elif q == 0x06:
                arg = struct.unpack(">I", data[pos:pos + 4])[0]; pos += 4
            else:
                raise ValueError("bad const q %x" % q)
        elif op == 0x05:
            arg = struct.unpack(">HB", data[pos:pos + 3]); pos += 3
        elif op in (0x1B, 0x1D, 0x1E, 0x1F, 0x25, 0x23, 0x24, 0x28, 0x29):
            arg = struct.unpack(">i", data[pos:pos + 4])[0]; pos += 4
        elif op == 0x21:
            arg = struct.unpack(">HhH", data[pos:pos + 6]); pos += 6
        elif op == 0x2C:
            arg = struct.unpack(">II", data[pos:pos + 8]); pos += 8
        elif op in (0x0B, 0x0C) and q == 0x24:
            arg = struct.unpack(">H", data[pos:pos + 2])[0]; pos += 2
        elif op in (0x02, 0x06, 0x07, 0x08, 0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x0E, 0x0F, 0x10, 0x11, 0x12, 0x13, 0x14,
                    0x15, 0x16, 0x17, 0x18, 0x19, 0x1A, 0x20, 0x22, 0x2A, 0x2B, 0x2D):
            pass
        else:
            raise ValueError("unknown opcode %02x at %d" % (op, off))
        ins.append((off, op, q, arg))
    if pos != end:
        raise ValueError("desync")
    return ins


class ScriptInfo:
    """Result of scanning one compiled script."""

    def __init__(self):
        self.calls = []      # dicts: fn, args, cmp(op,val)|None, neg
        self.other = set()   # names of other (unmodelled) engine calls
        self.has_or = False
        self.branches = 0
        self.exec_targets = []
        self.convs = []
        self.error = None
        self.size = 0


def scan_ncs_ins(ins):
    si = ScriptInfo()
    for i, (off, op, q, arg) in enumerate(ins):
        if op == 0x07:
            si.has_or = True
        elif op in (0x1F, 0x25):
            si.branches += 1
        elif op == 0x05:
            rid, argc = arg
            name = FNAME.get(rid, "routine%d" % rid)
            if name not in KNOWN:
                if name not in BENIGN:
                    si.other.add(name)
                continue
            # arguments: nearest preceding pushes, first parameter nearest
            args = []
            j = i - 1
            ok = True
            for _ in range(argc):
                if ok and j >= 0 and ins[j][1] == 0x04:
                    args.append(ins[j][3]); j -= 1
                elif ok and j >= 0 and ins[j][1] == 0x03:
                    args.append("?"); j -= 1
                else:
                    ok = False
                    args.append("?")
            c = {"fn": name, "args": args, "cmp": None, "neg": False, "idx": i}
            # comparison / negation context
            nxt = ins[i + 1] if i + 1 < len(ins) else None
            nxt2 = ins[i + 2] if i + 2 < len(ins) else None
            if nxt and nxt[1] == 0x22:
                c["neg"] = True
            elif nxt and nxt[1] == 0x04 and nxt[2] == 0x03 and nxt2 and nxt2[1] in CMP and nxt2[2] == 0x20:
                c["cmp"] = (CMP[nxt2[1]], nxt[3])
            elif nxt and nxt[1] in CMP and nxt[2] == 0x20 and j >= 0 and ins[j][1] == 0x04 and ins[j][2] == 0x03:
                c["cmp"] = (FLIP[CMP[nxt[1]]], ins[j][3])
            si.calls.append(c)
            if name == "ExecuteScript" and args and isinstance(args[0], str) and args[0] != "?":
                si.exec_targets.append(args[0].lower())
            if name in ("ActionStartConversation", "BeginConversation"):
                a = args[0] if name == "BeginConversation" else (args[1] if len(args) > 1 else "?")
                if isinstance(a, str) and a != "?":
                    si.convs.append(a.lower())
    return si


# --------------------------------------------------------------------------
# Journal
# --------------------------------------------------------------------------


class Journal:
    def __init__(self, res):
        data, src = res.get("global", "jrl")
        self.source = src
        self.cats = OrderedDict()  # tag(lower) -> dict
        root = gread(data)
        for c in root.get_list("Categories"):
            f = gfields(c)
            tag = s(f.get("Tag")).lower()
            ents = OrderedDict()
            for e in f.get("EntryList", []):
                ef = gfields(e)
                ents[int(ef["ID"])] = {"end": bool(ef.get("End", 0)), "text": res.loc(ef.get("Text"))}
            self.cats[tag] = {"tag": s(f.get("Tag")), "name": res.loc(f.get("Name")),
                              "plot_index": f.get("PlotIndex"), "priority": f.get("Priority"),
                              "planet": f.get("PlanetID"), "entries": ents}

    def cat(self, plot):
        return self.cats.get(plot.lower()) if isinstance(plot, str) else None

    def first_stage(self, plot):
        c = self.cat(plot)
        return min(c["entries"]) if c and c["entries"] else None


# --------------------------------------------------------------------------
# Symbolic NCS execution (conditions + action scripts)
# --------------------------------------------------------------------------
# Values: ('c',v) constant | ('call',fn,args) known read call | ('cmp',op,l,r) | ('not',x)
#         ('and',l,r) | ('or',l,r) | ('u',text) unknown
# The interpreter forks on JZ/JNZ with a symbolic condition (bounded), so a
# conditional script becomes a DNF of atoms.  Atoms:
#   ('j',plot,op,n) journal   ('n',name,op,n) global number   ('b',name,bool) global bool
#   ('u',text) soft: unmodelled condition (noted)   ('x',text) hard: needs manual review


class SymFail(Exception):
    pass


TRACK = {"AddJournalQuestEntry", "RemoveJournalQuestEntry", "SetGlobalNumber", "SetGlobalBoolean",
         "ExecuteScript", "StartNewModule", "ActionStartConversation", "BeginConversation"}
READS = {"GetJournalEntry", "GetGlobalNumber", "GetGlobalBoolean", "GetGlobalString"}
NEG = {"==": "!=", "!=": "==", ">=": "<", ">": "<=", "<": ">=", "<=": ">"}


def C(v):
    return ("c", v)


def mk_not(x):
    if x[0] == "c":
        return C(int(not x[1]))
    if x[0] == "not":
        return x[1]
    return ("not", x)


def mk_cmp(op, l, r):
    if l[0] == "c" and r[0] == "c":
        a, b = l[1], r[1]
        try:
            return C(int({"==": a == b, "!=": a != b, ">=": a >= b, ">": a > b, "<": a < b, "<=": a <= b}[op]))
        except TypeError:
            pass
    return ("cmp", op, l, r)


def mk_bool(kind, l, r):
    if l[0] == "c" and r[0] == "c":
        return C(int((bool(l[1]) and bool(r[1])) if kind == "and" else (bool(l[1]) or bool(r[1]))))
    return (kind, l, r)


class _St:
    __slots__ = ("pc", "stack", "call", "alts", "bp")

    def __init__(self):
        self.pc = 0; self.stack = []; self.call = []; self.alts = [frozenset()]; self.bp = []

    def fork(self):
        n = _St()
        n.pc = self.pc; n.stack = list(self.stack); n.call = list(self.call)
        n.alts = list(self.alts); n.bp = list(self.bp)
        return n


def reduce_alts(alts, cap=64):
    """OR of AND-sets of literals (expr,truth): merge x&e | x&!e -> x, drop supersets."""
    cur = set(alts)
    changed = True
    while changed:
        changed = False
        lst = sorted(cur, key=len)
        for i, a in enumerate(lst):
            if a not in cur:
                continue
            for b in lst[i + 1:]:
                if b not in cur:
                    continue
                if a <= b:
                    cur.discard(b); changed = True; continue
                if len(a) == len(b):
                    d = a ^ b
                    if len(d) == 2:
                        x, y = tuple(d)
                        if x[0] == y[0] and x[1] != y[1]:
                            cur.discard(a); cur.discard(b); cur.add(a & b); changed = True
                            break
            if changed:
                break
    if len(cur) > cap:
        raise SymFail("condition alternatives cap")
    return sorted(cur, key=lambda s_: (len(s_), repr(s_)))


def sym_exec(ins, params=None, stra="", strb="", max_states=600, max_steps=200000):
    """Path-merging symbolic execution.  Returns (done_states, visited_instruction_indexes, events).
    event = (ins_index, fn, args, alts)  where alts = list of frozenset of (expr,truth) literals."""
    offs = {o: i for i, (o, _, _, _) in enumerate(ins)}
    heap = []
    pend = {}
    ctr = [0]
    done, events, visited = [], [], set()
    keyvisits = {}

    def push(st):
        key = (st.pc, tuple(st.stack), tuple(st.call), tuple(st.bp))
        ex = pend.get(key)
        if ex is not None:
            ex.alts = reduce_alts(ex.alts + st.alts)
            return
        pend[key] = st
        heapq.heappush(heap, (st.pc, ctr[0], key)); ctr[0] += 1
        if len(pend) > max_states:
            raise SymFail("state cap")

    push(_St())
    steps = 0
    while heap:
        _pc, _c, key = heapq.heappop(heap)
        st = pend.pop(key, None)
        if st is None:
            continue
        steps += 1
        if steps > max_steps:
            raise SymFail("step cap")
        keyvisits[key] = keyvisits.get(key, 0) + 1
        if keyvisits[key] > 40:
            continue  # loop guard: drop path
        if st.pc >= len(ins):
            done.append(st); continue
        i = st.pc
        off, op, q, arg = ins[i]
        visited.add(i)
        st.pc += 1
        S = st.stack
        finished = False
        if op == 0x04:
            S.append(C(arg))
        elif op == 0x02:
            S.append(C(0))
        elif op == 0x03:
            o, sz = arg
            src = len(S) + o // 4
            if src < 0 or sz % 4:
                raise SymFail("CPTOPSP")
            S.extend(S[src:src + sz // 4])
        elif op == 0x01:
            o, sz = arg
            dst = len(S) + o // 4
            n = sz // 4
            if dst < 0 or n > len(S):
                raise SymFail("CPDOWNSP")
            S[dst:dst + n] = S[len(S) - n:]
        elif op == 0x1B:
            n = -arg // 4
            if n < 0 or n > len(S):
                raise SymFail("MOVSP")
            del S[len(S) - n:]
        elif op in (0x23, 0x24):
            idx = len(S) + arg // 4
            if 0 <= idx < len(S):
                S[idx] = ("u", "incdec")
        elif op == 0x21:
            size, offset, keep = arg
            n = size // 4
            if n > len(S):
                raise SymFail("DESTRUCT")
            removed = S[len(S) - n:]
            kept = removed[offset // 4:offset // 4 + keep // 4]
            del S[len(S) - n:]
            S.extend(kept)
        elif op == 0x05:
            rid, argc = arg
            f = FN[rid] if rid < len(FN) else None
            if f is None or argc > len(f.params):
                raise SymFail("ACTION %d" % rid)
            args = []
            for k in range(argc):
                pt = f.params[k].datatype.name
                n = 3 if pt == "VECTOR" else (0 if pt == "ACTION" else 1)
                if n > len(S):
                    raise SymFail("ACTION stack")
                if n == 1:
                    args.append(S.pop())
                elif n == 3:
                    for _ in range(3):
                        S.pop()
                    args.append(("u", "vector"))
                else:
                    args.append(("u", "action"))
            name = f.name
            rt = f.returntype.name
            if name in TRACK:
                events.append((i, name, tuple(args), tuple(st.alts)))
            if name == "GetScriptParameter":
                a0 = args[0]
                res = C(params.get(a0[1], 0)) if (params is not None and a0[0] == "c") else ("u", "GetScriptParameter")
            elif name == "GetScriptStringParameter":
                res = C(stra) if params is not None else ("u", "GetScriptStringParameter")
            elif name in READS:
                res = ("call", name, tuple(args))
            else:
                res = ("u", name)
            if rt == "VOID":
                pass
            elif rt == "VECTOR":
                S.extend([("u", name)] * 3)
            else:
                S.append(res)
        elif op in (0x06, 0x0A):
            b = S.pop(); a = S.pop(); S.append(mk_bool("and", a, b))
        elif op == 0x07:
            b = S.pop(); a = S.pop(); S.append(mk_bool("or", a, b))
        elif op in (0x0B, 0x0C) and q == 0x24:
            n = arg // 4
            del S[len(S) - 2 * n:]
            S.append(("u", "structcmp"))
        elif op in CMP:
            if len(S) < 2:
                raise SymFail("cmp stack")
            b = S.pop(); a = S.pop()
            S.append(mk_cmp(CMP[op], a, b))
        elif op == 0x22:
            S.append(mk_not(S.pop()))
        elif op in (0x08, 0x09, 0x11, 0x12, 0x13, 0x14, 0x15, 0x16, 0x17, 0x18):
            if q in (0x3A, 0x3B):
                del S[len(S) - 6:]; S.extend([("u", "vec")] * 3)
            elif q in (0x3C, 0x3D):
                del S[len(S) - 4:]; S.extend([("u", "vec")] * 3)
            else:
                if len(S) < 2:
                    raise SymFail("arith stack")
                b = S.pop(); a = S.pop()
                if a[0] == "c" and b[0] == "c" and isinstance(a[1], int) and isinstance(b[1], int) and op in (0x14, 0x15, 0x16):
                    S.append(C(a[1] + b[1] if op == 0x14 else a[1] - b[1] if op == 0x15 else a[1] * b[1]))
                elif a[0] == "c" and b[0] == "c" and isinstance(a[1], str) and isinstance(b[1], str) and op == 0x14:
                    S.append(C(a[1] + b[1]))
                else:
                    S.append(("u", "arith"))
        elif op in (0x19, 0x1A):
            x = S.pop()
            S.append(C(-x[1]) if (x[0] == "c" and isinstance(x[1], int) and op == 0x19) else ("u", "unary"))
        elif op == 0x1D:
            st.pc = offs[off + arg]
        elif op == 0x1E:
            st.call.append(st.pc); st.pc = offs[off + arg]
        elif op == 0x20:
            if st.call:
                st.pc = st.call.pop()
            else:
                finished = True
        elif op in (0x1F, 0x25):
            v = S.pop()
            tgt = offs[off + arg]
            if v[0] == "c":
                taken = (not v[1]) if op == 0x1F else bool(v[1])
                if taken:
                    st.pc = tgt
            else:
                other = st.fork()
                other.pc = tgt
                other.alts = [a | {(v, op == 0x25)} for a in st.alts]
                st.alts = [a | {(v, op == 0x1F)} for a in st.alts]
                push(other)
        elif op in (0x2C, 0x2D):
            pass
        elif op == 0x2A:
            S.append(("bp", len(S))); st.bp.append(len(S))
        elif op == 0x2B:
            if not S or not st.bp:
                raise SymFail("RESTOREBP")
            S.pop(); st.bp.pop()
        elif op == 0x27:  # CPTOPBP: script-level global read; value unknown (BP convention unverified)
            S.extend([("u", "script global")] * (arg[1] // 4))
        elif op in (0x26, 0x28, 0x29):
            pass
        else:
            raise SymFail("opcode %02x" % op)
        if finished:
            done.append(st)
        else:
            push(st)
    return done, visited, events


def _prod(a, b, cap=32):
    out = []
    for x in a:
        for y in b:
            out.append(x | y)
            if len(out) >= cap:
                return out
    return out


def _const_name(v):
    return v[1] if v[0] == "c" and isinstance(v[1], str) else None


def to_atoms(e, truth, depth=0):
    """DNF: list of frozensets of atoms such that (e is truthy) == truth."""
    if depth > 30:
        return [frozenset([("x", "expression too deep")])]
    k = e[0]
    if k == "c":
        return [frozenset()] if bool(e[1]) == truth else []
    if k == "not":
        return to_atoms(e[1], not truth, depth + 1)
    if k == "and":
        if truth:
            return _prod(to_atoms(e[1], True, depth + 1), to_atoms(e[2], True, depth + 1))
        return to_atoms(e[1], False, depth + 1) + to_atoms(e[2], False, depth + 1)
    if k == "or":
        if truth:
            return to_atoms(e[1], True, depth + 1) + to_atoms(e[2], True, depth + 1)
        return _prod(to_atoms(e[1], False, depth + 1), to_atoms(e[2], False, depth + 1))
    if k == "call":
        fn, args = e[1], e[2]
        nm = _const_name(args[0]) if args else None
        if nm is None:
            return [frozenset([("x", "%s with non-constant id" % fn)])]
        if fn == "GetJournalEntry":
            return [frozenset([("j", nm.lower(), ">=", 1) if truth else ("j", nm.lower(), "==", 0)])]
        if fn == "GetGlobalNumber":
            return [frozenset([("n", nm, "!=" if truth else "==", 0)])]
        if fn == "GetGlobalBoolean":
            return [frozenset([("b", nm, truth)])]
        return [frozenset([("u", "%s(%s)" % (fn, nm))])]
    if k == "cmp":
        op, l, r = e[1], e[2], e[3]
        if l[0] == "c" and r[0] != "c":
            l, r = r, l
            op = FLIP[op]
        if r[0] == "c" and isinstance(r[1], int):
            c = r[1]
            if l[0] == "call" and l[1] in ("GetJournalEntry", "GetGlobalNumber", "GetGlobalBoolean"):
                nm = _const_name(l[2][0]) if l[2] else None
                if nm is None:
                    return [frozenset([("x", "%s with non-constant id" % l[1])])]
                o = op if truth else NEG[op]
                if l[1] == "GetJournalEntry":
                    return [frozenset([("j", nm.lower(), o, c)])]
                if l[1] == "GetGlobalNumber":
                    return [frozenset([("n", nm, o, c)])]
                if o == "==":
                    return [frozenset([("b", nm, bool(c))])]
                if o == "!=":
                    return [frozenset([("b", nm, not bool(c))])]
                return [frozenset([("x", "bool compare %s %s" % (o, c))])]
            if l[0] in ("cmp", "not", "and", "or") and c in (0, 1) and op in ("==", "!="):
                same = (op == "==") == (c == 1)
                return to_atoms(l, truth if same else not truth, depth + 1)
        what = l[1] if l[0] in ("u", "call") else l[0]
        return [frozenset([("u", "comparison on %s" % what)])]
    return [frozenset([("u", e[1] if len(e) > 1 else "unknown")])]


def atoms_to_cond(atoms):
    cd = Cond()
    for a in sorted(atoms, key=repr):
        if a[0] == "j":
            if a[2] == "!=":
                if a[3] == 0:
                    cd.add_journal(a[1], ">=", 1)
                else:
                    cd.review.append("journal %s != %s not expressible" % (a[1], a[3]))
            else:
                cd.add_journal(a[1], a[2], a[3])
        elif a[0] == "n":
            cd.add_gnum(a[1], a[2], a[3])
        elif a[0] == "b":
            cd.add_gbool(a[1], a[2])
        elif a[0] == "u":
            if a[1] not in cd.notes:
                cd.notes.append(a[1])
        elif a[0] == "x":
            if a[1] not in cd.review:
                cd.review.append(a[1])
    return cd


class Cond:
    """AND-set of parsed conditions."""

    def __init__(self):
        self.journal = {}   # plot(lower) -> [min, max]  (None = unbounded)
        self.gnum = []      # (name, op, value)
        self.gbool = {}     # name -> bool
        self.review = []    # hard
        self.notes = []     # soft: unmodelled but non-blocking
        self.dead = False

    def add_journal(self, plot, op, v):
        p = plot.lower()
        lo, hi = self.journal.get(p, [None, None])
        if op == "==":
            lo = v if lo is None else max(lo, v); hi = v if hi is None else min(hi, v)
        elif op == ">=":
            lo = v if lo is None else max(lo, v)
        elif op == ">":
            lo = v + 1 if lo is None else max(lo, v + 1)
        elif op == "<=":
            hi = v if hi is None else min(hi, v)
        elif op == "<":
            hi = v - 1 if hi is None else min(hi, v - 1)
        self.journal[p] = [lo, hi]
        if lo is not None and hi is not None and lo > hi:
            self.dead = True

    def add_gnum(self, name, op, v):
        t = (name, op, v)
        if t not in self.gnum:
            self.gnum.append(t)
        # cheap contradiction check: x == a and x == b
        if op == "==":
            for (n2, o2, v2) in self.gnum:
                if n2 == name and o2 == "==" and v2 != v:
                    self.dead = True
                if n2 == name and o2 == "!=" and v2 == v:
                    self.dead = True

    def add_gbool(self, name, val):
        if name in self.gbool and self.gbool[name] != val:
            self.dead = True
        self.gbool[name] = val

    def to_json(self, journal):
        out = []
        for p, (lo, hi) in sorted(self.journal.items()):
            d = {"plot": journal.cats[p]["tag"] if p in journal.cats else p}
            if lo is not None:
                d["min_stage"] = lo
            if hi is not None:
                d["max_stage"] = hi
            out.append({"journal": d})
        for n, op, v in self.gnum:
            out.append({"global_number": {"name": n, "op": op, "value": v}})
        for n, v in sorted(self.gbool.items()):
            out.append({"global_bool": {"name": n, "value": v}})
        return out


def alive(atoms):
    return not atoms_to_cond(atoms).dead


class ScriptCache:
    def __init__(self, res):
        self.res = res
        self.c = {}
        self.i = {}
        self.q = {}

    def ins(self, name, mod):
        k = (name.lower(), mod)
        if k not in self.i:
            data, src = self.res.get(name, "ncs", mod)
            if data is None:
                self.i[k] = (None, "script not found")
            else:
                try:
                    self.i[k] = (disasm(data), None)
                except Exception as e:  # noqa
                    self.i[k] = (None, str(e))
        return self.i[k]

    def info(self, name, mod):
        k = (name.lower(), mod)
        if k not in self.c:
            ins, err = self.ins(name, mod)
            si = ScriptInfo()
            if ins is None:
                si.error = err
            else:
                si = scan_ncs_ins(ins)
            self.c[k] = si
        return self.c[k]

    def closure(self, name, mod, depth=3, seen=None):
        seen = seen if seen is not None else set()
        n = name.lower()
        if n in seen or not n:
            return []
        seen.add(n)
        si = self.info(n, mod)
        out = [(n, si)]
        if depth > 0:
            for t in si.exec_targets:
                out += self.closure(t, mod, depth - 1, seen)
        return out

    def sym(self, name, mod, params, stra, strb):
        k = (name.lower(), mod, tuple(sorted(params.items())) if params is not None else None, stra, strb)
        if k not in self.q:
            ins, err = self.ins(name, mod)
            if ins is None:
                self.q[k] = ("err", err)
            else:
                try:
                    self.q[k] = ("ok", sym_exec(ins, params, stra, strb), ins)
                except SymFail as e:
                    self.q[k] = ("fail", str(e), ins)
                except (IndexError, KeyError) as e:
                    self.q[k] = ("fail", "interpreter error %r" % e, ins)
        return self.q[k]


def script_alts(name, mod, sc, params, stra, strb, truth):
    """Alternatives (frozensets of atoms) under which script `name` returns `truth`."""
    r = sc.sym(name, mod, params, stra, strb)
    if r[0] == "err":
        return [frozenset([("x", "cond script %s: %s" % (name, r[1]))])]
    if r[0] == "fail":
        # flat fallback
        si = sc.info(name, mod)
        return [frozenset([("x", "cond script %s not fully analysable (%s)" % (name, r[1]))])]
    done, _vis, _ev = r[1]
    alts = []
    for p in done:
        ret = p.stack[0] if p.stack else C(0)
        for lits in p.alts:
            base = [frozenset()]
            for (e, tr) in lits:
                base = _prod(base, to_atoms(e, tr))
            alts += _prod(base, to_atoms(ret, truth))
    out = []
    for a in alts:
        if a not in out and alive(a):
            out.append(a)
    return out[:16]


def link_alts(lf, mod, sc):
    """Condition alternatives for a dialog link (Active/Active2/Not/Logic/Params)."""
    def one(script, prefix_b, notflag):
        if not script:
            return None
        params = {n: int(lf.get("Param%d%s" % (n, "b" if prefix_b else ""), 0) or 0) for n in range(1, 6)}
        stra = s(lf.get("ParamStrB" if prefix_b else "ParamStrA"))
        return script_alts(script, mod, sc, params, stra, s(lf.get("ParamStrB")), not notflag)
    a1 = one(s(lf.get("Active")).lower(), False, bool(lf.get("Not")))
    a2 = one(s(lf.get("Active2")).lower(), True, bool(lf.get("Not2")))
    if a1 is None and a2 is None:
        return [frozenset()]
    if a2 is None:
        return a1
    if a1 is None:
        return a2
    if int(lf.get("Logic", 0) or 0) == 1:  # OR
        return (a1 + a2)[:16]
    return _prod(a1, a2, 16)


def _arg(v):
    return v[1] if v[0] == "c" else "?"


def effects_from_script(name, mod, sc, params=None, stra="", strb="", depth=3, _seen=None):
    """Effects (journal / global / module) of an action script.
    Each effect has gate_alts: list of frozensets of atoms (alternatives under which it executes)."""
    _seen = _seen if _seen is not None else set()
    out = []
    if not name:
        return out
    key = (name.lower(), tuple(sorted(params.items())) if params else None, stra)
    if key in _seen or depth < 0:
        return out
    _seen = _seen | {key}
    r = sc.sym(name, mod, params if params is not None else None, stra, strb)
    if r[0] == "err":
        return [{"kind": "error", "script": name, "msg": r[1], "gate_alts": [frozenset()]}]
    if r[0] == "fail":
        # flat fallback: calls with constant args only, gating approximate
        si = sc.info(name, mod)
        flat_gate = frozenset([("x", "script %s: symbolic analysis failed (%s); flat scan, gating approximate" % (name, r[1]))])
        for c in si.calls:
            a = c["args"]
            if c["fn"] in ("AddJournalQuestEntry", "RemoveJournalQuestEntry", "SetGlobalNumber", "SetGlobalBoolean", "StartNewModule"):
                e = {"script": name, "gate_alts": [flat_gate]}
                if c["fn"] == "AddJournalQuestEntry":
                    e.update(kind="journal_add", plot=a[0] if a else "?", stage=a[1] if len(a) > 1 else "?")
                elif c["fn"] == "RemoveJournalQuestEntry":
                    e.update(kind="journal_remove", plot=a[0] if a else "?")
                elif c["fn"] == "StartNewModule":
                    e.update(kind="start_module", module=a[0] if a else "?")
                else:
                    e.update(kind="global_set", name=a[0] if a else "?", value=a[1] if len(a) > 1 else "?")
                out.append(e)
            elif c["fn"] == "ExecuteScript" and a and a[0] != "?":
                for ce in effects_from_script(a[0], mod, sc, None, "", "", depth - 1, _seen):
                    ce = dict(ce); ce["gate_alts"] = [g | flat_gate for g in ce["gate_alts"]]
                    out.append(ce)
        return out
    done, visited, events = r[1]
    for (idx, fn, args, alts) in events:
        base = []
        for lits in alts:
            b0 = [frozenset()]
            for (e, tr) in lits:
                b0 = _prod(b0, to_atoms(e, tr))
            base += b0
        base = [b for b in dict.fromkeys(base) if alive(b)][:8]
        if not base:
            continue
        a = [_arg(x) for x in args]
        e = {"script": name, "gate_alts": base}
        if fn == "AddJournalQuestEntry":
            e.update(kind="journal_add", plot=a[0], stage=a[1] if len(a) > 1 else "?")
        elif fn == "RemoveJournalQuestEntry":
            e.update(kind="journal_remove", plot=a[0])
        elif fn in ("SetGlobalNumber", "SetGlobalBoolean"):
            e.update(kind="global_set", name=a[0], value=a[1] if len(a) > 1 else "?")
        elif fn == "StartNewModule":
            e.update(kind="start_module", module=a[0])
        elif fn == "ExecuteScript":
            if isinstance(a[0], str) and a[0] != "?":
                for ce in effects_from_script(a[0], mod, sc, None, "", "", depth - 1, _seen):
                    ce = dict(ce)
                    ce["gate_alts"] = _prod(base, ce["gate_alts"], 8)
                    out.append(ce)
            continue
        else:
            continue
        out.append(e)
    # deferred blocks (ActionDoCommand / DelayCommand bodies) are skipped by the straight-line walk:
    si = sc.info(name, mod)
    for c in si.calls:
        if c["idx"] in visited:
            continue
        a = c["args"]
        gate = [frozenset([("x", "inside deferred ActionDoCommand/DelayCommand block; gating not analysed")])]
        if c["fn"] == "AddJournalQuestEntry":
            out.append({"kind": "journal_add", "plot": a[0], "stage": a[1] if len(a) > 1 else "?", "script": name, "gate_alts": gate})
        elif c["fn"] in ("SetGlobalNumber", "SetGlobalBoolean"):
            out.append({"kind": "global_set", "name": a[0], "value": a[1] if len(a) > 1 else "?", "script": name, "gate_alts": gate})
        elif c["fn"] == "StartNewModule":
            out.append({"kind": "start_module", "module": a[0], "script": name, "gate_alts": gate})
    return out


# --------------------------------------------------------------------------
# Dialog analysis
# --------------------------------------------------------------------------
DLG_CAP = 20000


def analyze_dlg(name, mod, res, sc, journal):
    """Return (effects, info).  effect = dict(kind, plot, stage, atoms(frozenset), node, via, notes...)."""
    data, src = res.get(name, "dlg", mod)
    if data is None:
        return None, {"error": "dlg not found", "name": name}
    root = gread(data)
    entries = [gfields(e) for e in root.get_list("EntryList")]
    replies = [gfields(e) for e in root.get_list("ReplyList")]
    starts = []
    for e in root.get_list("StartingList"):
        starts.append(gfields(e))
    out = []
    used = set()
    capped = False
    reached = {}   # (kind, idx) -> list of minimal atom-sets already expanded
    nstates = [0]
    stack = []

    def note_scripts(lf):
        for k in ("Active", "Active2"):
            if s(lf.get(k)):
                used.add(s(lf.get(k)).lower())

    for st in starts:
        note_scripts(st)
        for alt in link_alts(st, mod, sc):
            stack.append(("E", int(st["Index"]), alt))
    node_cache = {}

    def node_effects(kind, idx, node):
        k = (kind, idx)
        if k in node_cache:
            return node_cache[k]
        effs = []
        quest = s(node.get("Quest"))
        txt = res.loc(node.get("Text"))
        if quest:
            effs.append({"kind": "journal_add", "plot": quest, "stage": int(node.get("QuestEntry", 0) or 0),
                         "gate_alts": [frozenset()], "script": None, "via": "node Quest/QuestEntry",
                         "text": txt[:60]})
        for sk, pb, sb in (("Script", "", "A"), ("Script2", "b", "B")):
            scr = s(node.get(sk)).lower()
            if scr:
                used.add(scr)
                params = {n: int(node.get("ActionParam%d%s" % (n, pb), 0) or 0) for n in range(1, 6)}
                for e in effects_from_script(scr, mod, sc, params, s(node.get("ActionParamStr" + sb)), s(node.get("ActionParamStrB"))):
                    e = dict(e); e["via"] = "node %s %s" % (sk, scr)
                    effs.append(e)
        node_cache[k] = effs
        return effs

    while stack:
        kind, idx, atoms = stack.pop()
        lst = reached.setdefault((kind, idx), [])
        if any(o <= atoms for o in lst):
            continue  # already expanded under weaker (or equal) conditions
        nstates[0] += 1
        if nstates[0] > DLG_CAP:
            capped = True
            break
        lst.append(atoms)
        node = (entries if kind == "E" else replies)[idx]
        for e in node_effects(kind, idx, node):
            for g in e["gate_alts"]:
                ee = dict(e)
                ee["atoms"] = atoms | g
                ee["node"] = "%s%d" % (kind, idx)
                out.append(ee)
        for l in node.get("RepliesList" if kind == "E" else "EntriesList", []):
            lf = gfields(l)
            note_scripts(lf)
            for alt in link_alts(lf, mod, sc):
                na = atoms | alt
                if alive(na):
                    stack.append(("R" if kind == "E" else "E", int(lf["Index"]), na))
    for key in ("EndConversation", "EndConverAbort"):
        scr = s(root.get_string(key) if root.exists(key) else "").lower()
        if scr:
            used.add(scr)
            for e in effects_from_script(scr, mod, sc, {n: 0 for n in range(1, 6)}, "", ""):
                for g in e["gate_alts"]:
                    ee = dict(e)
                    ee["atoms"] = g | frozenset([("u", "runs on any conversation path (%s)" % key)])
                    ee["node"] = key
                    ee["via"] = key + " script " + scr
                    out.append(ee)
    # drop duplicates
    seen_e = set()
    ded = []
    for e in out:
        k = (e["kind"], str(e.get("plot", e.get("name", e.get("module")))).lower(), str(e.get("stage", e.get("value"))), e["atoms"], e["node"])
        if k in seen_e:
            continue
        seen_e.add(k); ded.append(e)
    return ded, {"source": src, "capped": capped, "nodes": len(entries) + len(replies), "scripts": sorted(used)}


# --------------------------------------------------------------------------
# Module extraction
# --------------------------------------------------------------------------
SCRIPT_SKIP = {"TemplateResRef", "Conversation", "Tag", "Portrait", "Appearance", "Description"}


def script_slots(f):
    """all resref-valued script slots of a template/instance field dict"""
    r = {}
    for k, v in f.items():
        if (k.startswith("Script") or (k.startswith("On") and k not in SCRIPT_SKIP)) and type(v).__name__ == "ResRef":
            if str(v):
                r[k] = str(v).lower()
    return r


def vec(f, a, b, c):
    try:
        return [round(float(f[a]), 3), round(float(f[b]), 3), round(float(f[c]), 3)]
    except Exception:
        return None


# Exits that are started by a trigger's conversation (shuttles etc.), found by hand because the script analysis
# cannot follow ActionStartConversation with a computed dialog name. Add more here as they are discovered.
MANUAL_EXITS = {
    "232tel": [{"kind": "trigger", "tag": "tr_shuttle_launch", "to_module": "261tel", "dest_text": "Shuttle to the Polar Plateau"}],
}


# Hand-written quest sub-steps. The game's journal only says "find a shuttle"; the real steps live in scripts and
# global variables. Each entry becomes an extra "?" marker (flagged step=true) whose text replaces the journal text in the
# tracker while its conditions hold. Conditions: journal range + global values. Add more as they are worked out.
J = lambda plot, lo, hi: {"journal": {"plot": plot, "min_stage": lo, "max_stage": hi}}
G = lambda name, op, v: {"global_number": {"name": name, "op": op, "value": v}}
MANUAL_STEPS = [
    {"module": "232tel", "quest": "ehstolen", "kind": "placeable", "tag": "CivilFootLkerS",
     "conds": [J("ehstolen", 50, 98), G("232TEL_Shuttle", "==", 0)],
     "text": "Find the shuttle ignition passcodes: search the footlocker at the south end of the base."},
    {"module": "232tel", "quest": "ehstolen", "kind": "placeable", "tag": "CivilFootLkerS",
     "conds": [J("ehstolen", 50, 98), G("232TEL_Shuttle", "==", 2)],
     "text": "Find the shuttle ignition passcodes: search the footlocker at the south end of the base."},
    {"module": "232tel", "quest": "ehstolen", "kind": "trigger", "tag": "tr_shuttle_launch",
     "conds": [J("ehstolen", 50, 98), G("232TEL_Shuttle", "==", 1)],
     "text": "You have the passcodes. Open the underground hangar doors, then board the shuttle."},
    {"module": "232tel", "quest": "ehstolen", "kind": "trigger", "tag": "tr_shuttle_launch",
     "conds": [J("ehstolen", 50, 98), G("232TEL_Shuttle", "==", 3)],
     "text": "Board the shuttle to the polar region."},
]


def load_manual_steps():
    """data/manual_steps.json: [{module, quest, kind, tag, min_stage, max_stage, text, globals?[{name,op,value}]}]"""
    path = os.path.join(ROOT, "data", "manual_steps.json")
    out = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for e in json.load(f):
                conds = [J(e["quest"], int(e.get("min_stage", 1)), int(e.get("max_stage", 9999)))]
                for g in e.get("globals", []) or []:
                    conds.append(G(g["name"], g["op"], g["value"]))
                out.append({"module": e["module"].lower(), "quest": e["quest"], "kind": e["kind"], "tag": e["tag"],
                            "conds": conds, "text": e["text"]})
    return out


def process_module(mod, res, sc, journal, log):
    mf, used = res.module_files(mod)
    rec = {"module": mod, "containers": used, "problems": []}
    # the area resref is NOT always the module name (e.g. 205tel uses area 204tel): ask module.ifo
    area = mod
    ifo_d0, _ = res.get("module", "ifo", mod)
    if ifo_d0:
        ifo0 = gfields(gread(ifo_d0))
        ea = s(ifo0.get("Mod_Entry_Area")).lower()
        if ea:
            area = ea
        al = ifo0.get("Mod_Area_list")
        rec["areas"] = [s(gfields(x).get("Area_Name")).lower() for x in al] if al else []
    if (area, "are") not in mf:
        ares = sorted(n for (n, x) in mf if x == "are")
        if len(ares) == 1:
            area = ares[0]
        else:
            raise RuntimeError("cannot determine area resref (IFO entry area %r, AREs in module: %s)" % (area, ares))
    rec["area"] = area
    are_d, are_src = res.get(area, "are", mod)
    are = gread(are_d)
    af = gfields(are)
    mp = gfields(af["Map"]) if "Map" in af else {}
    cal = {k: (round(float(v), 6) if isinstance(v, float) else v) for k, v in mp.items()}
    map_out = OrderedDict()
    map_out["area_resref"] = area
    map_out["area_name"] = res.loc(af.get("Name"))
    map_out["area_tag"] = s(af.get("Tag"))
    for k in ("MapPt1X", "MapPt1Y", "MapPt2X", "MapPt2Y", "WorldPt1X", "WorldPt1Y", "WorldPt2X", "WorldPt2Y",
              "MapZoom", "MapResX", "NorthAxis"):
        map_out[k] = cal.get(k)
    for k, v in cal.items():
        if k not in map_out:
            map_out[k] = v  # any other present Map fields
    map_out["area_flags"] = af.get("Flags")
    map_out["area_scripts"] = {k: s(v).lower() for k, v in af.items() if k.startswith("On") and s(v)}
    def _f(k):
        v = map_out.get(k)
        return v if isinstance(v, (int, float)) else None
    pts = [_f(k) for k in ("MapPt1X", "MapPt1Y", "MapPt2X", "MapPt2Y", "WorldPt1X", "WorldPt1Y", "WorldPt2X", "WorldPt2Y")]
    map_out["calibration_valid"] = (all(v is not None for v in pts) and pts[0] != pts[2] and pts[1] != pts[3]
                                    and pts[4] != pts[6] and pts[5] != pts[7])
    if not map_out["calibration_valid"]:
        map_out["calibration_note"] = "map points absent, zero or degenerate in this ARE - no usable minimap calibration"

    git_d, _ = res.get(area, "git", mod)
    git = gread(git_d)

    def tmpl(ext, tr):
        if not tr:
            return {}
        d, _ = res.get(tr, ext, mod)
        return gfields(gread(d)) if d else {}

    # ---- instances ---------------------------------------------------------
    inst = []  # dict(kind, tag, resref, pos, conv, scripts, extra)
    transitions = []
    waypoints = []
    for kind, lst, ext in (("npc", "Creature List", "utc"), ("door", "Door List", "utd"),
                           ("placeable", "Placeable List", "utp"), ("trigger", "TriggerList", "utt"),
                           ("waypoint", "WaypointList", "utw")):
        if not git.exists(lst):
            continue
        for e in git.get_list(lst):
            gf = gfields(e)
            tr = s(gf.get("TemplateResRef")).lower()
            tf = tmpl(ext, tr)
            if tr and not tf:
                rec["problems"].append("template %s.%s missing" % (tr, ext))
            f = dict(tf); f.update({k: v for k, v in gf.items() if k != "Geometry"})
            tag = s(f.get("Tag"))
            if kind in ("npc", "placeable") or not tag:
                tag = s(tf.get("Tag")) or tag
            pos = vec(gf, "XPosition", "YPosition", "ZPosition") or vec(gf, "X", "Y", "Z")
            conv = s(f.get("Conversation")).lower()
            slots = script_slots(tf)
            slots.update(script_slots(gf))
            i = {"kind": kind, "tag": tag, "resref": tr, "pos": pos, "conv": conv, "scripts": slots,
                 "name": res.loc(f.get("FirstName") or f.get("LocalizedName") or f.get("LocName")) if kind != "trigger" else res.loc(f.get("LocalizedName"))}
            lm = s(f.get("LinkedToModule"))
            if kind == "trigger" and lm:
                i["kind"] = "transition"
            if kind in ("door", "trigger") and lm:
                transitions.append({"kind": "door" if kind == "door" else "trigger", "tag": tag, "resref": tr,
                                    "to_module": lm.lower(), "to_waypoint": s(f.get("LinkedTo")),
                                    "pos": pos, "dest_text": res.loc(f.get("TransitionDestin"))})
            if kind == "waypoint":
                note = ""
                if f.get("HasMapNote"):
                    note = res.loc(f.get("MapNote"))
                waypoints.append({"tag": tag, "name": i["name"], "pos": pos,
                                  "map_note": note, "map_note_enabled": bool(f.get("MapNoteEnabled", 0)) if note else None})
            inst.append(i)
            if os.environ.get("KQ_DUMP"):
                print("OBJ", i["kind"], i["tag"], i["resref"], i["pos"], i["conv"], i["scripts"], i["name"])

    # ---- scripted exits: triggers / doors / placeables whose scripts start another module (shuttles, lifts) ----
    have_tr = set((t["tag"].lower(), t["to_module"]) for t in transitions)
    for i in inst:
        if i["kind"] not in ("trigger", "door", "placeable") or not i["scripts"]:
            continue
        for slot, scr in list(i["scripts"].items()):
            if not scr or not isinstance(scr, str):
                continue
            try:
                effs = effects_from_script(scr.lower(), mod, sc, None, "", "", 3, None)
            except Exception:  # noqa
                continue
            for e in effs:
                mdl = e.get("module")
                if e.get("kind") != "start_module" or not isinstance(mdl, str) or mdl in ("", "?"):
                    continue
                key = (i["tag"].lower(), mdl.lower())
                if key in have_tr:
                    continue
                have_tr.add(key)
                transitions.append({"kind": i["kind"], "tag": i["tag"], "resref": i["resref"], "to_module": mdl.lower(),
                                    "to_waypoint": "", "pos": i["pos"], "dest_text": i["name"], "scripted": True})

    # ---- hand-curated exits the script analysis cannot see (the exit is a dialog started by a trigger) ----
    for ov in MANUAL_EXITS.get(mod.lower(), []):
        if (ov["tag"].lower(), ov["to_module"]) in have_tr:
            continue
        pos = None
        for i in inst:
            if i["kind"] == ov["kind"] and i["tag"].lower() == ov["tag"].lower():
                pos = i["pos"]
                break
        transitions.append({"kind": ov["kind"], "tag": ov["tag"], "resref": "", "to_module": ov["to_module"], "to_waypoint": "",
                            "pos": pos, "dest_text": ov["dest_text"], "scripted": True, "manual": True})

    # ---- group by (kind, tag) ------------------------------------------------
    groups = OrderedDict()
    for i in inst:
        k = (i["kind"], i["tag"].lower())
        g = groups.setdefault(k, {"kind": i["kind"], "tag": i["tag"], "resref": i["resref"], "positions": [],
                                  "convs": set(), "scripts": {}, "name": i["name"]})
        if i["pos"]:
            g["positions"].append(i["pos"])
        if i["conv"]:
            g["convs"].add(i["conv"])
        for sk, sv in i["scripts"].items():
            g["scripts"].setdefault(sv, set()).add(sk)

    # ---- effects --------------------------------------------------------------
    raw = []  # (group-key, effect dict)
    dlg_bound = set()
    dlg_info = {}
    used_scripts = set()
    for k, g in groups.items():
        for dn in sorted(g["convs"]):
            eff, info = analyze_dlg(dn, mod, res, sc, journal)
            dlg_info[dn] = info
            dlg_bound.add(dn)
            if eff is None:
                rec["problems"].append("dialog %s: %s" % (dn, info.get("error")))
                continue
            if info.get("capped"):
                rec["problems"].append("dialog %s: traversal cap hit, results partial" % dn)
            for sn in info.get("scripts", []):
                used_scripts.update(n for n, _ in sc.closure(sn, mod))
            for e in eff:
                e["origin"] = "dlg:" + dn
                raw.append((k, e))
        for sn, slots in sorted(g["scripts"].items()):
            used_scripts.update(n for n, _ in sc.closure(sn, mod))
            for e in effects_from_script(sn, mod, sc):
                e = dict(e)
                e["atoms"] = None
                e["via"] = "%s script %s (%s)" % (g["kind"], sn, "/".join(sorted(slots)))
                e["origin"] = "script:" + sn
                e["node"] = None
                for ga in e["gate_alts"]:
                    e2 = dict(e); e2["atoms"] = ga
                    raw.append((k, e2))

    # unbound effects: area/module scripts, other module scripts, unattached dialogs
    unbound = []
    area_scripts = set(map_out["area_scripts"].values())
    ifo_d, _ = res.get(mod, "ifo", mod)
    ifo_scripts = set()
    if ifo_d:
        for kk, vv in gfields(gread(ifo_d)).items():
            if kk.startswith("Mod_On") and s(vv):
                ifo_scripts.add(s(vv).lower())
    all_ncs = sorted(n for (n, x) in mf if x == "ncs")
    seen_unb = set()

    def add_unbound(e, origin):
        e = dict(e); e["origin"] = origin
        k = (e["kind"], str(e.get("plot", e.get("name", e.get("module")))).lower(), str(e.get("stage", e.get("value"))), origin)
        if k not in seen_unb:
            seen_unb.add(k); unbound.append(e)

    for sn in sorted(area_scripts | ifo_scripts):
        used_scripts.update(n for n, _ in sc.closure(sn, mod))
        for e in effects_from_script(sn, mod, sc):
            add_unbound(e, "area/module script:" + sn)
    for n in all_ncs:
        if n in used_scripts:
            continue
        for e in effects_from_script(n, mod, sc):
            add_unbound(e, "module script not referenced by any placed object/dialog: " + n)
    for (n, x) in sorted(mf):
        if x == "dlg" and n not in dlg_bound:
            eff, info = analyze_dlg(n, mod, res, sc, journal)
            for e in (eff or []):
                add_unbound(e, "dialog not attached to a placed object: " + n)
    started = set()
    for n in all_ncs:
        started.update(sc.info(n, mod).convs)

    # ---- markers ---------------------------------------------------------------
    markers = []
    bucket = OrderedDict()
    for gk, e in raw:
        if e["kind"] != "journal_add":
            continue
        plot, stg = e["plot"], e["stage"]
        key = (gk, str(plot).lower(), stg if isinstance(stg, int) else str(stg))
        bucket.setdefault(key, {"plot": plot, "stage": stg, "variants": []})["variants"].append(e)

    for (gk, plot_l, stg), b in bucket.items():
        g = groups[gk]
        plot, stage = b["plot"], b["stage"]
        sets = []  # minimal atom-sets
        for e in b["variants"]:
            at = e["atoms"] or frozenset()
            if not alive(at):
                continue
            if not any(o <= at for o, _ in sets):
                sets = [(o, ee) for o, ee in sets if not at <= o]
                sets.append((at, e))
        overflow = len(sets) > 4
        for ci, (at, e) in enumerate(sets[:4]):
            cd = atoms_to_cond(at)
            review = list(cd.review)
            notes = list(cd.notes)
            cat = journal.cat(plot) if isinstance(plot, str) else None
            if cat is None:
                review.append("plot id %r not found in global.jrl" % (plot,))
            if not isinstance(stage, int):
                review.append("stage is not a constant")
            if overflow:
                review.append("more than 4 distinct condition variants; only first 4 emitted")
            mtype = "objective"
            if cat and isinstance(stage, int):
                if stage not in cat["entries"]:
                    review.append("stage %s not defined in category" % stage)
                first = min(cat["entries"]) if cat["entries"] else None
                ent = cat["entries"].get(stage)
                lo = cd.journal.get(plot.lower(), [None, None])[0]
                if g["kind"] == "npc" and e["origin"].startswith("dlg:"):
                    if ent and ent["end"]:
                        mtype = "turn_in"
                    elif stage == first and lo in (None, 0):
                        mtype = "available"
                    else:
                        mtype = "active"
                lo_, hi_ = cd.journal.get(plot.lower(), [None, None])
                if hi_ is None or hi_ >= stage:
                    cd.add_journal(plot, "<", stage)  # implicit "not yet reached"
                if cd.dead:
                    continue
            mk = OrderedDict()
            mk["id"] = "%s:%s:%s:%s:%d" % (mod, plot_l, stg, g["tag"].lower() or g["resref"], ci)
            mk["quest"] = cat["tag"] if cat else s(plot)
            mk["type"] = mtype
            mk["target"] = OrderedDict([("kind", g["kind"]), ("tag", g["tag"]), ("resref", g["resref"])])
            if g["positions"]:
                mk["target"]["pos"] = g["positions"][0]
                mk["target"]["instances"] = len(g["positions"])
            mk["conditions"] = cd.to_json(journal)
            qn = cat["name"] if cat else ""
            st_txt = ""
            if cat and isinstance(stage, int) and stage in cat["entries"]:
                st_txt = cat["entries"][stage]["text"].replace("\n", " ").strip()[:190]
            who = g["name"] or g["tag"]
            mk["label"] = "%s - %s [stage %s]" % (qn or s(plot), who, stage)
            mk["stage"] = stage if isinstance(stage, int) else None
            mk["stage_text"] = st_txt
            mk["source"] = "%s%s | %s" % (e.get("via", ""), (" node %s" % e["node"]) if e.get("node") else "", e["origin"])
            mk["review"] = sorted(set(review))
            mk["notes"] = sorted(set(notes))
            markers.append(mk)

    # effects for non-journal objects (global-only) counted as notes
    rec["markers"] = markers
    rec["transitions"] = transitions
    rec["waypoints"] = waypoints
    rec["map"] = map_out
    rec["unbound_effects"] = unbound
    rec["groups"] = len(groups)
    rec["script_started_dialogs"] = sorted(started)
    rec["dlg_info"] = dlg_info
    rec["ncs_count"] = len(all_ncs)
    return rec


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
HEADER = [
    "quests.json - generated by tools/extract_quests.py from the INSTALLED game files (read-only). Human-editable.",
    "Resource precedence: Override > Workshop(208580) > Modules(.mod | .rim+_s.rim+_dlg.erf) > BIF via chitin.key.",
    "modules.<name>.map = area calibration from the .are Map struct (MapPt1/2 X,Y are normalised 0..1 map coords; WorldPt1/2 X,Y world coords;",
    "  MapZoom, MapResX, NorthAxis as stored). calibration_valid=false means a field was absent/zero/degenerate (no usable minimap).",
    "  Module name != area resref in some modules (e.g. module 205tel uses area 204tel); map.area_resref says which ARE was read (module.ifo Mod_Entry_Area).",
    "markers[]: shown when ALL entries of 'conditions' hold.  type: available | active | turn_in | objective.",
    "  journal: {plot, min_stage?, max_stage?}  -> current GetJournalEntry(plot) must be within [min,max]; missing min = 0, missing max = unbounded.",
    "  global_number: {name, op in ==,!=,<,<=,>,>=, value}   global_bool: {name, value}",
    "  Each marker also carries an implicit 'not yet done' journal bound (max_stage = stage-1) so it disappears once the quest advances.",
    "  target.kind: npc | door | transition | waypoint  (extension: placeable | trigger).  target.pos = first placed instance, instances = count.",
    "  'review' lists HARD reasons a marker needs human checking (script not analysable, non-constant ids, deferred blocks...). Empty = automatic.",
    "  'notes' lists SOFT caveats: conditions the extractor cannot model (local flags, credits, items, class...) and ignored; the marker may show when the game would not.",
    "  'source' says which dialog node / script produced it.  Edit freely; re-running the extractor overwrites this file.",
    "modules.<name>.transitions / waypoints / unbound_effects are informational (for hand-authoring objective markers).",
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game", default=DEFAULT_GAME)
    ap.add_argument("--modules", default="")
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "quests.json"))
    ap.add_argument("--report", default=os.path.join(ROOT, "QUEST_REPORT.md"))
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    game = os.path.normpath(a.game)
    if os.path.normcase(os.path.abspath(a.out)).startswith(os.path.normcase(game)) or \
            os.path.normcase(os.path.abspath(a.report)).startswith(os.path.normcase(game)):
        sys.exit("refusing to write inside the game folder")
    t0 = time.time()
    res = Resolver(game)
    sc = ScriptCache(res)
    journal = Journal(res)
    mdir = os.path.join(game, "Modules")
    allmods = sorted({re.sub(r"(_s|_dlg)?\.(rim|erf|mod)$", "", f, flags=re.I).lower() for f in os.listdir(mdir)
                      if f.lower().endswith((".rim", ".erf", ".mod"))})
    mods = [m.strip().lower() for m in a.modules.split(",") if m.strip()] or allmods
    FILE_STEPS = load_manual_steps()
    out = OrderedDict()
    out["_comment"] = HEADER
    out["schema"] = 1
    out["journal"] = OrderedDict()
    for tg, c in journal.cats.items():
        out["journal"][tg] = OrderedDict([
            ("name", c["name"]), ("priority", c["priority"]), ("planet", c["planet"]),
            ("states", OrderedDict((str(i), {"end": e["end"], "text": e["text"].replace("\n", " ").strip()[:320]})
                                   for i, e in c["entries"].items()))])
    out["modules"] = OrderedDict()
    failed = {}
    recs = {}
    for m in mods:
        try:
            r = process_module(m, res, sc, journal, a.v)
        except Exception as ex:  # noqa
            failed[m] = "%s: %s" % (type(ex).__name__, ex)
            if a.v:
                import traceback; traceback.print_exc()
            continue
        recs[m] = r
        for ms in MANUAL_STEPS + FILE_STEPS:
            if ms["module"] != m:
                continue
            cat = journal.cat(ms["quest"])
            qn = cat["name"] if cat else ms["quest"]
            pos = None
            for g in (r.get("groups_pos") or []):
                pass
            r["markers"].append({
                "id": "%s:%s:step:%s:%d" % (m, ms["quest"], ms["tag"].lower(), len(r["markers"])),
                "quest": ms["quest"], "type": "objective", "step": True,
                "target": {"kind": ms["kind"], "tag": ms["tag"], "resref": "", "pos": pos, "instances": 1},
                "conditions": ms["conds"],
                "label": "%s - %s [step]" % (qn, ms["tag"]),
                "stage": 0, "stage_text": ms["text"], "source": "hand-written step", "review": [], "notes": []})
        out["modules"][m] = OrderedDict([
            ("map", r["map"]), ("markers", r["markers"]), ("transitions", r["transitions"]),
            ("waypoints", r["waypoints"]),
            ("unbound_effects", [summ_eff(e) for e in r["unbound_effects"]]),
        ])
        if a.v:
            print("%-10s markers=%d unbound=%d problems=%d" % (m, len(r["markers"]), len(r["unbound_effects"]), len(r["problems"])))
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
    write_report(a, res, sc, journal, recs, failed, allmods, mods, time.time() - t0)
    print("modules ok=%d failed=%d markers=%d -> %s" % (len(recs), len(failed),
          sum(len(r["markers"]) for r in recs.values()), a.out))


def summ_eff(e):
    d = OrderedDict()
    d["kind"] = e["kind"]
    for k in ("plot", "stage", "name", "value", "module", "msg"):
        if k in e:
            d[k] = e[k]
    ga = e.get("gate_alts") or e.get("atoms")
    if e.get("atoms"):
        d["gate"] = sorted(repr(a) for a in e["atoms"])
    d["origin"] = e.get("origin")
    return d


def write_report(a, res, sc, journal, recs, failed, allmods, mods, secs):
    # global script index: which scripts anywhere (all modules + BIF) add which plot
    plot_refs = defaultdict(lambda: {"modules": set(), "markers": 0, "clean": 0, "strict": 0, "unbound": 0, "scripts": set()})
    for m, r in recs.items():
        for mk in r["markers"]:
            p = plot_refs[mk["quest"].lower()]
            p["modules"].add(m); p["markers"] += 1
            if not mk["review"]:
                p["clean"] += 1
                if not mk["notes"]:
                    p["strict"] += 1
        for e in r["unbound_effects"]:
            if e["kind"] == "journal_add" and isinstance(e["plot"], str):
                p = plot_refs[e["plot"].lower()]
                p["modules"].add(m); p["unbound"] += 1; p["scripts"].add(e["origin"])
    # BIF scripts
    bif_plots = defaultdict(set)
    for (n, x), (bi, ri) in res.bif_index.items():
        if x == "ncs":
            si = sc.info(n, None)
            for c in si.calls:
                if c["fn"] == "AddJournalQuestEntry" and c["args"] and isinstance(c["args"][0], str):
                    bif_plots[c["args"][0].lower()].add(n)
    # classify
    cls = {"mapped": [], "review": [], "script_only": [], "no_ref": []}
    for tag, cat in journal.cats.items():
        p = plot_refs.get(tag)
        if p and p["clean"]:
            cls["mapped"].append(tag)
        elif p and p["markers"]:
            cls["review"].append(tag)
        elif (p and p["unbound"]) or tag in bif_plots:
            cls["script_only"].append(tag)
        else:
            cls["no_ref"].append(tag)
    nm = len(recs)
    tot_markers = sum(len(r["markers"]) for r in recs.values())
    clean = sum(1 for r in recs.values() for mk in r["markers"] if not mk["review"])
    L = []
    L.append("# QUEST_REPORT (generated by tools/extract_quests.py)\n")
    L.append("Run time %.1fs. Game: `%s`\n" % (secs, a.game))
    L.append("Resource sources used: %s. Steam Workshop folder for 208580: **%s**. Override folder has %d entries "
             "(none are quest/area/script resources; only `handmaiden.DLG` is a data override)."
             % (dict(res.stats), "present" if res.workshop_present else "absent (not installed)", len(res.override)))
    L.append("\n## Coverage\n")
    L.append("- Modules in Modules/: %d; requested: %d; processed OK: %d; failed: %d" % (len(allmods), len(mods), nm, len(failed)))
    L.append("- Markers emitted: %d (no review flags: %d; with review flags: %d)" % (tot_markers, clean, tot_markers - clean))
    withnotes = sum(1 for r in recs.values() for mk in r["markers"] if not mk["review"] and mk["notes"])
    L.append("  - of the %d without review flags, %d carry soft notes (an unmodelled condition such as a local flag / credits / item check was ignored); %d have neither" % (clean, withnotes, clean - withnotes))
    from collections import Counter as _C
    L.append("  - by type: %s" % dict(_C(mk["type"] for r in recs.values() for mk in r["markers"])))
    L.append("  - by target kind: %s" % dict(_C(mk["target"]["kind"] for r in recs.values() for mk in r["markers"])))
    L.append("  - modules with at least one marker: %d of %d processed" % (sum(1 for r in recs.values() if r["markers"]), nm))
    L.append("  - modules with a usable minimap calibration: %d of %d processed" % (sum(1 for r in recs.values() if r["map"]["calibration_valid"]), nm))
    L.append("- global.jrl journal categories (quests): %d" % len(journal.cats))
    L.append("  - mapped automatically (>=1 marker without review flags): **%d**" % len(cls["mapped"]))
    L.append("    - of those, high confidence (>=1 marker with neither review flags nor soft notes): %d" % sum(1 for tg in cls["mapped"] if plot_refs[tg]["strict"]))
    L.append("  - markers exist but all need manual review: **%d**" % len(cls["review"]))
    L.append("  - script-only / cutscene (journal set only by scripts not bound to a placed NPC/object, incl. BIF global scripts): **%d**" % len(cls["script_only"]))
    L.append("  - no constant reference found anywhere in the scanned scripts/dialogs (cut content, or id built at runtime, or set from saved-game/other containers): **%d**" % len(cls["no_ref"]))
    L.append("\nCaveat: 'mapped' means a marker's trigger point (a dialog node or object script) was found, not that the marker is "
             "guaranteed correct in play; the scripts are scanned statically, gating logic is approximated (see review flags).\n")
    L.append("## Failed modules\n")
    if failed:
        for m, why in failed.items():
            L.append("- %s: %s" % (m, why))
    else:
        L.append("- none")
    mp = [m for m, r in recs.items() if not r["map"]["calibration_valid"]]
    L.append("\n## Modules without valid map calibration (Map struct fields absent)\n")
    L.append(", ".join(mp) if mp else "- none")
    L.append("\n## Per-module summary\n")
    L.append("| module | area | markers | clean | unbound journal effects | transitions | problems |")
    L.append("|---|---|---|---|---|---|---|")
    for m, r in recs.items():
        L.append("| %s | %s | %d | %d | %d | %d | %d |" % (m, r["map"]["area_name"][:40], len(r["markers"]),
                 sum(1 for x in r["markers"] if not x["review"]),
                 sum(1 for e in r["unbound_effects"] if e["kind"] == "journal_add"), len(r["transitions"]), len(r["problems"])))
    L.append("\n## Problems\n")
    anyp = False
    for m, r in recs.items():
        for p in r["problems"]:
            anyp = True
            L.append("- %s: %s" % (m, p))
    if not anyp:
        L.append("- none")
    for title, key in (("Quests needing manual review (markers all flagged)", "review"),
                       ("Quests set only by scripts / cutscenes (no placed-object marker)", "script_only"),
                       ("Quests with no constant reference found", "no_ref")):
        L.append("\n## %s\n" % title)
        for t in cls[key]:
            c = journal.cats[t]
            extra = ""
            if t in plot_refs:
                extra = " modules=%s" % ",".join(sorted(plot_refs[t]["modules"]))
            L.append("- `%s` - %s%s" % (c["tag"], c["name"] or "(unnamed)", extra))
    L.append("\n## Quests mapped automatically\n")
    for t in cls["mapped"]:
        c = journal.cats[t]
        L.append("- `%s` - %s (modules: %s)" % (c["tag"], c["name"] or "(unnamed)", ",".join(sorted(plot_refs[t]["modules"]))))
    with open(a.report, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
