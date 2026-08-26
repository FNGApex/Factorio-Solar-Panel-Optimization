"""Standalone power at the blueprint's LITERAL coordinates.

Supply area of side S on an entity of side n is centred on the entity, so it
runs from  top-(S-n)/2  to  top+n-1+(S-n)/2 .

    substation  S=18, n=2  ->  top-8 .. top+9   (18 rows)
    medium pole S=7,  n=1  ->  top-3 .. top+3   ( 7 rows)
"""
import base64, json, sys, zlib

import os
SUPPLY = {'substation': int(os.environ.get('SUB_SUPPLY', 18)),
          'medium-electric-pole': int(os.environ.get('POLE_SUPPLY', 7))}
SIZE = {'solar-panel': 3, 'accumulator': 2, 'substation': 2,
        'medium-electric-pole': 1, 'roboport': 4}

def anchor(name, x, y):
    n = SIZE[name]
    return int(round(y - n / 2)), int(round(x - n / 2))

def footprint(name, x, y):
    top, left = anchor(name, x, y)
    n = SIZE[name]
    return [(top + dr, left + dc) for dr in range(n) for dc in range(n)]

def run(path, label):
    bp = json.loads(zlib.decompress(base64.b64decode(
        open(path).read().strip()[1:])))["blueprint"]
    ents = [(e["name"], e["position"]["x"], e["position"]["y"])
            for e in bp["entities"]]

    powered = set()
    for name, x, y in ents:
        if name not in SUPPLY:
            continue
        n, side = SIZE[name], SUPPLY[name]
        pad = (side - n) // 2
        top, left = anchor(name, x, y)
        for dr in range(-pad, n + pad):
            for dc in range(-pad, n + pad):
                powered.add((top + dr, left + dc))

    counts, dark = {}, []
    for name, x, y in ents:
        counts[name] = counts.get(name, 0) + 1
        if not any(t in powered for t in footprint(name, x, y)):
            dark.append((name, x, y))
    print(f"{label}")
    for k in ('solar-panel', 'accumulator'):
        if k in counts:
            missing = sum(1 for n, _, _ in dark if n == k)
            print(f"    {k:<16} {counts[k]-missing:>3} connected of {counts[k]}")
    print(f"    total unpowered: {len(dark)}")

run(sys.argv[1], sys.argv[2])
