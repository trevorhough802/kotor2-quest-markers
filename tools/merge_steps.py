import json, re, sys, os
out = sys.argv[1]
raw = open(out, encoding="utf-8", errors="replace").read()
res = json.loads(raw)["result"]
j = json.load(open("data/quests.json", encoding="utf-8"))["journal"]
cur = json.load(open("data/manual_steps.json", encoding="utf-8"))
seen = {(c["module"], c["quest"].lower(), c["tag"].lower(), c["min_stage"], c["max_stage"]) for c in cur}
inv = {}
def has(mod, kind, tag):
    if mod not in inv:
        p = "data/inv/%s.txt" % mod
        inv[mod] = [l.split(" ", 2)[:2] for l in open(p, encoding="utf-8")] if os.path.exists(p) else []
    return any(k == kind and t.lower() == tag.lower() for k, t in inv[mod])
add = rej = 0
reasons = {}
for s in res["confirmed"]:
    q = s["quest"].lower(); m = s["module"].lower()
    why = None
    if q not in j: why = "quest not in journal"
    elif not has(m, s["kind"], s["tag"]): why = "tag not in inventory"
    elif s["min_stage"] > s["max_stage"]: why = "bad range"
    elif len(s["text"]) > 150: s["text"] = s["text"][:147] + "..."
    key = (m, q, s["tag"].lower(), s["min_stage"], s["max_stage"])
    if not why and key in seen: why = "dup"
    if why:
        rej += 1; reasons[why] = reasons.get(why, 0) + 1; continue
    seen.add(key)
    cur.append({"module": m, "quest": q, "kind": s["kind"], "tag": s["tag"], "min_stage": s["min_stage"], "max_stage": s["max_stage"], "text": s["text"]})
    add += 1
json.dump(cur, open("data/manual_steps.json", "w", encoding="utf-8"), indent=1)
print("added", add, "rejected", rej, reasons, "total", len(cur), "unresolved", len(res.get("unresolved", [])), "unverified", len(res.get("rejected", [])))
