import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract_quests as eq
res = eq.Resolver(eq.DEFAULT_GAME)
sc = eq.ScriptCache(res)
j = eq.Journal(res)
r = eq.process_module(sys.argv[1], res, sc, j, False)
print([k for k in r.keys()])
gs = r['groups']
items = gs.values() if hasattr(gs, 'values') else gs
for g in items:
    t = str(g).lower()
    if g['kind'] in ('placeable','door') and ('shuttle' in t or 'ship' in t or 'lift' in t or 'ptel' in t): print(g['kind'], g['tag'], g['resref'], g['positions'][:2], g['convs'], g['scripts'], g['name'])
print('--- all placeables with conv or scripts')
for g in (gs.values() if hasattr(gs,'values') else gs):
    if g['kind']=='placeable' and (g['convs'] or g['scripts']): print(g['tag'], g['resref'], g['positions'][:1], g['convs'], g['scripts'], g['name'])
