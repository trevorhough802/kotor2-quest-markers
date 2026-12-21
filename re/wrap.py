import sys; sys.path.insert(0,"re")
import kre
lo,hi=int(sys.argv[1],16),int(sys.argv[2],16)
cur=None; body=[]
def flush():
    if cur is None: return
    ops=[ (m+" "+o) for a,sz,m,o,b in body if m not in("push","mov") or "ebp" not in o.split(",")[0]]
    print("%08x:"%cur," | ".join(("%s %s"%(m,o)) for a,sz,m,o,b in body if m not in ("int3",) and not (m=="mov" and o.startswith("ebp, esp")) and not (m=="push" and o=="ebp") and not (m=="pop" and o=="ebp") and not (m=="mov" and o.startswith("esp, ebp")))[:400])
for a,sz,m,o,b in kre.INS:
    if a<lo: continue
    if a>=hi: break
    if m=="push" and o=="ebp":
        flush(); cur=a; body=[]
    if cur is not None and m!="int3": body.append((a,sz,m,o,b))
flush()
