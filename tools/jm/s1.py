from jmlib import *
import sys
for s in sys.argv[1:]:
    for a in find_str(s):
        print(s,hex(a),repr(cstr(a,100)), [hex(x) for x in xrefs_imm(a)])
