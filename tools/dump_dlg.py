import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract_quests as eq
res = eq.Resolver(eq.DEFAULT_GAME)
mod, name = sys.argv[1], sys.argv[2]
d, src = res.get(name, "dlg", mod)
if not d: print("no dlg", name); sys.exit()
g = eq.gfields(eq.gread(d))
for lst in ("EntryList", "ReplyList"):
    for i, n in enumerate(g.get(lst, [])):
        f = eq.gfields(n)
        t = res.loc(f.get("Text"))
        sc = eq.s(f.get("Script"))
        if t or sc: print(lst[0], i, (t or "")[:170].replace("\n", " "), "| script:", sc)
