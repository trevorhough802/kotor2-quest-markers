import pefile,struct,sys
pe=pefile.PE('analysis/swkotor2.exe')
g=lambda v,n:pe.get_data(v-0x400000,n)
for a in sys.argv[1:]:
    v=int(a,16); col=struct.unpack('<I',g(v-4,4))[0]; td=struct.unpack('<I',g(col+12,4))[0]
    print(a,g(td+8,60).split(b'\0')[0])
