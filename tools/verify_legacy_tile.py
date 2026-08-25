"""Check a legacy blueprint exact-covers the 50x50 torus; print its network."""
import base64, json, sys, zlib
from collections import Counter
SIZE = {"solar-panel":3,"accumulator":2,"substation":2,"medium-electric-pole":1,"roboport":4}
bp = json.loads(zlib.decompress(base64.b64decode(open(sys.argv[1]).read().strip()[1:])))["blueprint"]
ents = [(e["name"], int(round(e["position"]["y"]-SIZE[e["name"]]/2)),
         int(round(e["position"]["x"]-SIZE[e["name"]]/2)), SIZE[e["name"]])
        for e in bp["entities"]]
rob = [(r,c) for n,r,c,_ in ents if n=="roboport"][0]
dr, dc = (23-rob[0]) % 50, (23-rob[1]) % 50
tiles = Counter()
for n,r,c,s in ents:
    for a in range(s):
        for b in range(s): tiles[((r+dr+a)%50, (c+dc+b)%50)] += 1
counts = Counter(n for n,_,_,_ in ents)
net = {}
for n,r,c,s in ents: net.setdefault(n, []).append(((r+dr)%50, (c+dc)%50))
network_tiles = counts["substation"]*4 + counts["medium-electric-pole"]
print(f"label            {bp.get('label')}")
print(f"shift applied    {(dr,dc)}")
print(f"torus cover      {len(tiles)}/2500   overlaps {sum(1 for v in tiles.values() if v>1)}")
print(f"counts           {dict(counts)}")
print(f"network tiles    {network_tiles}")
print(f"substations      {sorted(net.get('substation',[]))}")
print(f"medium poles     {sorted(net.get('medium-electric-pole',[]))}")
kwp, kwa = 42.0, 5000/100.8
p, a = counts["solar-panel"], counts["accumulator"]
for f in (0, 4):
    print(f"power (robo={f}a)  min({kwp*p:.1f}, {kwa*(a+f):.1f}) = {min(kwp*p, kwa*(a+f)):.1f} kW")
json.dump({k: sorted(v) for k,v in net.items()}, open(sys.argv[2], "w"))
