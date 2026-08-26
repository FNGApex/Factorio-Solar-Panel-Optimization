"""Are the distributors ONE electric network at the blueprint's real positions?

Power coverage and network connectivity are different questions. Every entity
can have a powered tile while the distributors themselves sit in two separate
networks - and then the tile has two power grids, not one, which is wrong even
though nothing shows as unpowered.

Wire reach is centre-to-centre and bounded by the SHORTER of the two ends.
"""
import base64, json, math, os, sys, zlib

WIRE = {'substation': float(os.environ.get('SUB_WIRE', 18)),
        'medium-electric-pole': float(os.environ.get('POLE_WIRE', 9))}
SIZE = {'substation': 2, 'medium-electric-pole': 1}

bp = json.loads(zlib.decompress(base64.b64decode(
    open(sys.argv[1]).read().strip()[1:])))["blueprint"]
nodes = [(e["name"], e["position"]["x"], e["position"]["y"])
         for e in bp["entities"] if e["name"] in WIRE]

n = len(nodes)
adj = {i: set() for i in range(n)}
for i, (ni, xi, yi) in enumerate(nodes):
    for j in range(i + 1, n):
        nj, xj, yj = nodes[j]
        limit = min(WIRE[ni], WIRE[nj])
        if math.hypot(xi - xj, yi - yj) <= limit:
            adj[i].add(j); adj[j].add(i)

seen, groups = set(), 0
for start in range(n):
    if start in seen:
        continue
    groups += 1
    stack = [start]; seen.add(start)
    while stack:
        u = stack.pop()
        for v in adj[u]:
            if v not in seen:
                seen.add(v); stack.append(v)
counts = {}
for name, _, _ in nodes:
    counts[name] = counts.get(name, 0) + 1
print(f"{sys.argv[2]:<40} {n} distributors {counts} -> {groups} network(s)"
      + ("  OK" if groups == 1 else "  *** SPLIT ***"))
