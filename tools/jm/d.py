import sys
from jmlib import *
va=int(sys.argv[1],16); n=int(sys.argv[2]) if len(sys.argv)>2 else 60
show(va,n,len(sys.argv)>3)
