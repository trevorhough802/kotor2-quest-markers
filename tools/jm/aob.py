import sys; sys.path.insert(0,'.')
from jmlib import *
pat=' '.join(sys.argv[1:]); r=aob_count(pat); print(len(r),[hex(x) for x in r[:10]])
