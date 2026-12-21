"""Writes data/inv/<module>.tsv: every placed object (kind, tag, resref, pos, conversation, name) for each module.
Read-only against the game files."""
import sys, os, io, contextlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["KQ_DUMP"] = "1"
import extract_quests as eq
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
out = os.path.join(root, "data", "inv")
os.makedirs(out, exist_ok=True)
res = eq.Resolver(eq.DEFAULT_GAME)
sc = eq.ScriptCache(res)
j = eq.Journal(res)
mdir = os.path.join(eq.DEFAULT_GAME, "Modules")
import re
mods = sorted({re.sub(r"(_s|_dlg)?\.(rim|erf|mod)$", "", f, flags=re.I).lower() for f in os.listdir(mdir) if f.lower().endswith((".rim", ".erf", ".mod"))})
for m in mods:
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            eq.process_module(m, res, sc, j, False)
    except Exception as ex:
        print(m, "failed", ex)
        continue
    lines = [l[4:] for l in buf.getvalue().splitlines() if l.startswith("OBJ ")]
    with open(os.path.join(out, m + ".txt"), "w", encoding="utf-8") as f:
        f.write("kind tag resref pos conversation scripts name\n")
        f.write("\n".join(lines) + "\n")
    print(m, len(lines))
