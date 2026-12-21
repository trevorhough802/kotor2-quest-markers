"""AOB scanner over .text of the analysis exe (read-only).
usage: aob_scan.py "<hex with ?? wildcards>" [pe_path] [--all]   (--all scans every section, not only .text)
Prints "matches: N" and each match VA (and RVA). Importable: aob_scan.scan(aob, path=DEF, allsec=False) -> [VA,...]"""
import sys, re, pefile
DEF = r"C:/Users/there/AppData/Local/Claude-Data/claude_pzs8sxrjxfjjc/scratch-workspaces/43efe08a-276e-41bd-b510-a592a5793cb5/0ccc0014-8b87-4cc8-ab5c-6fb02d417754/scratch-2026-12-19-83deef/analysis/swkotor2.exe"
_cache = {}
def compile_aob(s):
    pat = b""
    for t in s.replace(",", " ").split():
        pat += b"." if t in ("??", "?", "**") else re.escape(bytes([int(t, 16)]))
    return re.compile(pat, re.S)
def _secs(path):
    if path not in _cache:
        pe = pefile.PE(path); base = pe.OPTIONAL_HEADER.ImageBase
        _cache[path] = [(s.Name, base + s.VirtualAddress, s.get_data()) for s in pe.sections]
    return _cache[path]
def scan(aob, path=DEF, allsec=False):
    rx = compile_aob(aob); out = []
    for name, va, d in _secs(path):
        if not allsec and not name.startswith(b".text"): continue
        pos = 0
        while True:
            m = rx.search(d, pos)
            if not m: break
            out.append(va + m.start()); pos = m.start() + 1
    return out
if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    r = scan(a[0], a[1] if len(a) > 1 else DEF, "--all" in sys.argv)
    print("matches:", len(r))
    for v in r: print(hex(v), "rva", hex(v - 0x400000))
