"""Move an unpowered edge entity to its other wrapped position.

    uv run python tools/wrap_fix.py IN.txt OUT.txt

This is a POST-PROCESSING step on a finished blueprint, not part of the solver.
It exists because the packing models judge power on the torus, where an entity
that hangs off the bottom edge is lit by a distributor at the top. A single
pasted copy has no neighbour to supply that, so the entity sits dark - and the
fix is free, because the entity's two positions are the same entity.

On a torus an entity at row 49 spanning rows 49..51 and the same entity at
rows -1..1 are the SAME entity - the blueprint just has to choose which side of
the seam to draw it on. Only one of those choices sits inside the tile's own
supply areas, and the solver never had to care because its power rule allowed
wrapping. Choosing the other side costs nothing and makes the tile standalone.
"""
import base64, json, sys, zlib

# Legendary supply areas. Normal quality is 18 and 7; pass the right pair for
# whatever tile is being corrected.
import os
SUPPLY = {'substation': int(os.environ.get('SUB_SUPPLY', 28)),
          'medium-electric-pole': int(os.environ.get('POLE_SUPPLY', 17))}
SIZE = {'solar-panel': 3, 'accumulator': 2, 'substation': 2,
        'medium-electric-pole': 1, 'roboport': 4}
GRID = 50

def anchor(name, x, y):
    n = SIZE[name]
    return int(round(y - n / 2)), int(round(x - n / 2))

def footprint_at(name, top, left):
    n = SIZE[name]
    return [(top + dr, left + dc) for dr in range(n) for dc in range(n)]

def powered_set(ents):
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
    return powered

bp = json.loads(zlib.decompress(base64.b64decode(
    open(sys.argv[1]).read().strip()[1:])))
blue = bp["blueprint"]
ents = [(e["name"], e["position"]["x"], e["position"]["y"]) for e in blue["entities"]]
powered = powered_set(ents)

occupied = {}
for name, x, y in ents:
    top, left = anchor(name, x, y)
    for t in footprint_at(name, top, left):
        occupied[t] = (name, x, y)

fixed = 0
for entity in blue["entities"]:
    name = entity["name"]
    x, y = entity["position"]["x"], entity["position"]["y"]
    top, left = anchor(name, x, y)
    if any(t in powered for t in footprint_at(name, top, left)):
        continue
    print(f"  unpowered {name} at anchor {(top, left)}")
    for dy in (-GRID, 0, GRID):
        for dx in (-GRID, 0, GRID):
            if (dx, dy) == (0, 0):
                continue
            nt, nl = top + dy, left + dx
            tiles = footprint_at(name, nt, nl)
            if any(t in occupied and occupied[t][1:] != (x, y) for t in tiles):
                continue
            if any(t in powered for t in tiles):
                entity["position"]["x"] = x + dx
                entity["position"]["y"] = y + dy
                print(f"     -> moved to anchor {(nt, nl)} (shift {dx:+},{dy:+})")
                fixed += 1
                break
        else:
            continue
        break

blue["label"] = blue.get("label", "") + " (standalone-corrected)"
out = "0" + base64.b64encode(zlib.compress(json.dumps(bp).encode(), 9)).decode()
open(sys.argv[2], "w").write(out + "\n")
print(f"moved {fixed} entit{'y' if fixed == 1 else 'ies'}; written {sys.argv[2]}")
