import sys,re; sys.path.insert(0,"re")
import kre
for f in sys.argv[1:]:
    s=int(f,16); k=kre.IDX[s]; out=[]
    for i in range(k,k+3000):
        a,sz,m,o,b=kre.INS[i]
        if i>k and m=="push" and o=="ebp": break
        for mm in re.finditer(r"0x[0-9a-f]{6}",o):
            t=kre.cstr(int(mm.group(),16))
            if t and len(t)>3: out.append(t)
    print(f,out[:12])
