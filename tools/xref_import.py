"""Disassemble around every call to a named import in a PE (x86). Read-only static analysis.

usage: xref_import.py <pe> <ImportName> [before] [after]
Shows, for each call/jmp through the IAT slot of <ImportName> (directly or via a one-instruction
jmp thunk), the surrounding instructions with imported-function names and string pushes annotated.
"""
import sys
import pefile
import capstone

path, want = sys.argv[1], sys.argv[2]
before = int(sys.argv[3]) if len(sys.argv) > 3 else 24
after = int(sys.argv[4]) if len(sys.argv) > 4 else 10

pe = pefile.PE(path)
pe.parse_data_directories()
base = pe.OPTIONAL_HEADER.ImageBase

iat = {}
for e in pe.DIRECTORY_ENTRY_IMPORT:
    for i in e.imports:
        if i.name:
            iat[i.address] = e.dll.decode() + "!" + i.name.decode()

slots = [a for a, n in iat.items() if n.split("!")[1] == want]
print("slots for", want, [hex(a) for a in slots])

text = [s for s in pe.sections if s.Name.startswith(b".text")][0]
data = text.get_data()
tb = base + text.VirtualAddress
md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
ins = list(md.disasm(data, tb))
index = {i.address: k for k, i in enumerate(ins)}


def cstr(va):
    for s in pe.sections:
        lo = base + s.VirtualAddress
        if lo <= va < lo + s.SizeOfRawData:
            d = s.get_data()
            o = va - lo
            e = d.find(b"\0", o)
            if 0 < e - o < 80:
                t = d[o:e]
                if all(32 <= c < 127 for c in t):
                    return t.decode()
    return None


def slot_of(i):
    if "[" in i.op_str and i.mnemonic in ("call", "jmp"):
        try:
            return int(i.op_str.split("[")[1].split("]")[0], 16)
        except ValueError:
            return None
    return None


# thunks: 'jmp [slot]' instructions that are themselves the import wrapper
thunks = {i.address for i in ins if i.mnemonic == "jmp" and slot_of(i) in slots}
sites = []
for k, i in enumerate(ins):
    if i.mnemonic == "call":
        if slot_of(i) in slots:
            sites.append(k)
        else:
            try:
                tgt = int(i.op_str, 16)
            except ValueError:
                continue
            if tgt in thunks:
                sites.append(k)
print("call sites:", [hex(ins[k].address) for k in sites])


def show(k0, k1):
    for j in ins[max(0, k0):k1]:
        note = ""
        if j.mnemonic == "push" and j.op_str.startswith("0x"):
            c = cstr(int(j.op_str, 16))
            if c:
                note = '   ; "%s"' % c
        s = slot_of(j)
        if s in iat:
            note += "   ; " + iat[s]
        else:
            try:
                tgt = int(j.op_str, 16)
                if j.mnemonic == "call" and tgt in thunks:
                    note += "   ; thunk -> " + want
            except ValueError:
                pass
        print("%08x  %-6s %s%s" % (j.address, j.mnemonic, j.op_str, note))


for k in sites:
    print("\n=== %s call at %08x ===" % (want, ins[k].address))
    show(k - before, k + after)
