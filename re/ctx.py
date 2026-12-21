"""usage: ctx.py <call_target_va> [before=6] : for every call to target show preceding instructions (to see pushed args) + fn"""
import sys; sys.path.insert(0,"re")
import kre
t=int(sys.argv[1],16); bef=int(sys.argv[2]) if len(sys.argv)>2 else 6
aft=int(sys.argv[3]) if len(sys.argv)>3 else 1
for k,(a,sz,m,o,b) in enumerate(kre.INS):
    if m=="call" and o=="0x%x"%t:
        print("--- call @%08x [fn %08x]"%(a,kre.func_start(a)))
        for i in range(k-bef,k+aft+1): print("   ",kre.show(*kre.INS[i]))
