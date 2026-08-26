"""Stage A on the GPU: parallel stochastic local search over networks.

CP-SAT is the wrong tool for this stage and the measurements say so. Asked to
place 15 objects among ~5000 candidate positions under a connectivity
constraint, it spent an hour at 32 workers and 41 GB and returned nothing; the
lazy-cut formulation that does work streams networks slowly enough that a scan
of a few hundred takes hours.

But Stage A does not need a proof. It needs a STREAM of valid networks to feed
the Stage B oracle, which supplies every proof that matters. Stochastic local
search's defining weakness - it can never prove infeasibility - is irrelevant
here.

Why the GPU suits this problem specifically:

    every Stage A rule is a convolution with circular padding,
    and circular padding IS the torus.

The wrap-around that makes the MILP encoding awkward is the native boundary
mode for conv2d. What follows is the whole rule set as kernels:

    reach          box(substations, 22x22) + box(poles, 11x11) >= 1 everywhere
    roboport power box(substations, 18x18) + box(poles, 7x7) >= 1 on its tiles
    no overlap     box(substations, 2x2) + poles + reserved <= 1
    connectivity   label propagation over the 15 chosen objects
    colour cut     pole counts per parity class, two modulo conditions
    tiles as one   at least one wire link wrapping each axis

The last two are the conditions this project derived after Stage B refuted a
network that satisfied everything else - see docs/02-model.md 2.7 and
`network.periodic_certificate`. The wrap test here is the cheap NECESSARY half
of the periodic certificate; every network this tool emits is then checked
exactly on the CPU before it is written out, so the GPU never has the last word.

    .venv-gpu/bin/python tools/gpu_stage_a.py \
        config/runs/nauvis_normal_permanent_target8316kw_stage-a.toml \
        --batch 8192 --steps 4000 --out results/gpu_stage_a.json

Requires torch with a build that carries kernels for the local GPU. The RTX
5080 is Blackwell, compute capability sm_120, and needs cu128 or newer:

    uv venv --python 3.12 .venv-gpu
    uv pip install --python .venv-gpu --index-url \
        https://download.pytorch.org/whl/cu128 torch
    uv pip install --python .venv-gpu -e .
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import torch                                                # noqa: E402
import torch.nn.functional as F                             # noqa: E402

from factorio_solar import chart as chartmod                # noqa: E402
from factorio_solar import config as cfgmod                 # noqa: E402
from factorio_solar import network as netmod                # noqa: E402


# --- the rules as kernels --------------------------------------------------

def box_sum(grid, window, rows, cols, wrap=True):
    """For every tile, how many anchors sit in ``window`` around it.

    ``window`` is the package's ``(lo, hi)`` convention: a building at anchor
    `a` covers or reaches tile `t` when `t - a` lies in `[lo, hi]` on both
    axes. So

        out[t] = sum over d in [lo, hi] of grid[t - d]

    which is a box filter of side `hi - lo + 1`. torch's conv2d is a
    cross-correlation, `out[t] = sum_j xp[t + j] w[j]`, so the left pad has to
    be `hi` and the right pad `-lo` for the two to line up. Padding is
    circular, which is exactly the torus wrap - the reason this stage belongs
    on a GPU at all.

    Separable: a square box is one horizontal pass and one vertical pass, so
    the cost is 2k rather than k^2 per tile.
    """
    lo, hi = window
    size = hi - lo + 1
    mode = "circular" if wrap else "constant"
    padded = F.pad(grid, (hi, -lo, 0, 0), mode=mode)
    grid = F.conv2d(padded, torch.ones(1, 1, 1, size, device=grid.device,
                                       dtype=grid.dtype))
    padded = F.pad(grid, (0, 0, hi, -lo), mode=mode)
    return F.conv2d(padded, torch.ones(1, 1, size, 1, device=grid.device,
                                       dtype=grid.dtype))


def scatter_grid(positions, rows, cols):
    """Positions ``[B, N, 2]`` to an occupancy grid ``[B, 1, rows, cols]``.

    Counts rather than flags: two objects landing on one tile must show up as
    2 so the overlap term can see them.
    """
    batch, count, _ = positions.shape
    flat = positions[..., 0] * cols + positions[..., 1]
    grid = torch.zeros(batch, rows * cols, device=positions.device,
                       dtype=torch.float32)
    grid.scatter_add_(1, flat, torch.ones_like(flat, dtype=torch.float32))
    return grid.view(batch, 1, rows, cols)


class Geometry:
    """Every constant the scorer needs, read from the config, not hardcoded."""

    def __init__(self, config, device):
        self.rows, self.cols = config.rows, config.cols
        self.device = device
        self.substation = config.substation
        self.pole = config.medium_pole
        self.sub_reach_window = netmod.placement_window(config, config.substation)
        self.pole_reach_window = netmod.placement_window(config, config.medium_pole)
        self.sub_supply_window = config.substation.supply_window
        self.pole_supply_window = config.medium_pole.supply_window
        self.sub_occupy_window = (0, config.substation.size - 1)
        self.pole_occupy_window = (0, config.medium_pole.size - 1)
        self.building_sizes = sorted({config.solar.size,
                                      config.accumulator.size})
        self.sub_wire = float(config.substation.wire_reach)
        self.pole_wire = float(config.medium_pole.wire_reach)
        self.sub_offset = float(config.substation.wire_offset)
        self.pole_offset = float(config.medium_pole.wire_offset)

        reserved = netmod.reserved_tiles(config)
        mask = torch.zeros(self.rows * self.cols, dtype=torch.float32)
        for tile in reserved:
            mask[tile] = 1.0
        self.reserved = mask.view(1, 1, self.rows, self.cols).to(device)

        # the roboport's own tiles, which must end up powered
        robo = []
        for row, column in config.roboport_positions:
            root = row * self.cols + column
            for r in range(config.roboport.size):
                for c in range(config.roboport.size):
                    robo.append(((row + r) % self.rows) * self.cols
                                + (column + c) % self.cols)
        self.roboport_tiles = torch.tensor(sorted(set(robo)), dtype=torch.long,
                                           device=device)

        # positions a distributor may not take: anything overlapping a fixed
        # building. Sampling avoids them outright rather than paying a penalty.
        self.legal_sub = self._legal(config, config.substation, reserved)
        self.legal_pole = self._legal(config, config.medium_pole, reserved)
        # the same information as a lookup, for jitter moves that have to test
        # a proposal rather than draw a legal one
        self.legal_sub_mask = torch.zeros(self.rows * self.cols,
                                          dtype=torch.bool, device=device)
        self.legal_sub_mask[self.legal_sub] = True
        self.legal_pole_mask = torch.zeros(self.rows * self.cols,
                                           dtype=torch.bool, device=device)
        self.legal_pole_mask[self.legal_pole] = True

        # Legal pole positions split by colour class. The colour cut is a
        # condition on HOW MANY poles sit on each class, so if every chain
        # fixes its counts up front and only ever moves a pole within its own
        # class, the cut is satisfied by construction and the search never
        # spends a step on it. Two tiles apart on either axis is the same
        # colour, which is why a jitter can still move freely.
        pole_rows = self.legal_pole // self.cols
        pole_cols = self.legal_pole % self.cols
        colours = 2 * (pole_rows % 2) + (pole_cols % 2)
        self.legal_pole_by_colour = [self.legal_pole[colours == k]
                                     for k in range(4)]

    def _legal(self, config, spec, reserved):
        legal = []
        for root in range(self.rows * self.cols):
            row, column = divmod(root, self.cols)
            blocked = False
            for r in range(spec.size):
                for c in range(spec.size):
                    tile = (((row + r) % self.rows) * self.cols
                            + (column + c) % self.cols)
                    if tile in reserved:
                        blocked = True
                        break
                if blocked:
                    break
            if not blocked:
                legal.append(root)
        return torch.tensor(legal, dtype=torch.long, device=self.device)


def violations(subs, poles, geometry, wrap=True, standalone=False):
    """Score every candidate network. Zero means it satisfies every rule.

    The terms are weighted by how hard they are to repair, not by importance -
    they are all mandatory. An unreachable tile is usually one move away from
    fixed; a severed network is not.
    """
    rows, cols = geometry.rows, geometry.cols
    sub_grid = scatter_grid(subs, rows, cols)
    pole_grid = scatter_grid(poles, rows, cols)

    reach = (box_sum(sub_grid, geometry.sub_reach_window, rows, cols, wrap)
             + box_sum(pole_grid, geometry.pole_reach_window, rows, cols, wrap))
    unreached = (reach < 0.5).flatten(1).sum(1)

    occupancy = (box_sum(sub_grid, geometry.sub_occupy_window, rows, cols)
                 + pole_grid + geometry.reserved)
    overlaps = torch.clamp(occupancy - 1.0, min=0).flatten(1).sum(1)

    holes = _holes(occupancy, geometry, wrap)

    supply = (box_sum(sub_grid, geometry.sub_supply_window, rows, cols, wrap)
              + box_sum(pole_grid, geometry.pole_supply_window, rows, cols, wrap))
    robo = supply.flatten(1)[:, geometry.roboport_tiles].sum(1)
    robo_dark = (robo < 0.5).float()

    (components, row_wrap, col_wrap, spans,
     alone) = _graph_terms(subs, poles, geometry)

    colour_defect = _colour_defect(poles)

    return (10.0 * unreached
            + 50.0 * overlaps
            + 40.0 * (components - 1).clamp(min=0)
            + 30.0 * robo_dark
            + 15.0 * holes
            + 20.0 * colour_defect
            + 10.0 * ((~row_wrap).float() + (~col_wrap).float())
            + 30.0 * (~spans).float()
            # only demanded when the tile has to work on its own
            + (40.0 * (alone - 1).clamp(min=0) if standalone else 0.0))


def _holes(occupancy, geometry, wrap=True):
    """Free tiles that no panel and no accumulator could ever cover.

    The packing has to use EVERY tile - 2500 = 9*198 + 4*168 + 30 + 16 - so a
    single tile that admits no building at all refutes the network outright.
    The Stage B builder raises on exactly this before it even writes a model,
    and it accounted for 8 of the first 20 GPU networks the oracle refused.

    Two box filters per building. A 3x3 panel may be anchored at `a` when its
    whole footprint is free, which is a box sum of the occupancy; a tile is
    then coverable when some legal anchor's footprint reaches it, which is a
    box sum of the legal anchors over the same window.
    """
    rows, cols = geometry.rows, geometry.cols
    free = (occupancy < 0.5).float()
    coverable = torch.zeros_like(free)
    for size in geometry.building_sizes:
        footprint = box_sum(occupancy, (-(size - 1), 0), rows, cols, wrap)
        anchor_ok = (footprint < 0.5).float()
        coverable = coverable + box_sum(anchor_ok, (0, size - 1), rows, cols,
                                        wrap)
    return (free * (coverable < 0.5).float()).flatten(1).sum(1)


def _graph_terms(subs, poles, geometry):
    """Components, and whether any wire link crosses each seam.

    The wrap test is the cheap NECESSARY half of the periodic certificate: a
    cycle can only wind around an axis if some link crosses that axis's seam.
    It does not establish rank 2 with index 1 - `network.periodic_certificate`
    does that exactly, on the CPU, for the handful of networks that survive.
    """
    batch = subs.shape[0]
    centres = torch.cat([subs.float() + geometry.sub_offset,
                         poles.float() + geometry.pole_offset], dim=1)
    reaches = torch.cat([
        torch.full(subs.shape[:2], geometry.sub_wire, device=subs.device),
        torch.full(poles.shape[:2], geometry.pole_wire, device=poles.device),
    ], dim=1)
    count = centres.shape[1]

    delta_row = (centres[:, :, None, 0] - centres[:, None, :, 0]).abs()
    delta_col = (centres[:, :, None, 1] - centres[:, None, :, 1]).abs()
    wrapped_row = geometry.rows - delta_row
    wrapped_col = geometry.cols - delta_col
    row_gap = torch.minimum(delta_row, wrapped_row)
    col_gap = torch.minimum(delta_col, wrapped_col)

    limit = torch.minimum(reaches[:, :, None], reaches[:, None, :])
    linked = (row_gap ** 2 + col_gap ** 2) <= limit ** 2
    eye = torch.eye(count, dtype=torch.bool, device=subs.device)
    linked = linked & ~eye

    # a link that is only in range through the seam is one that wraps
    row_wrap = (linked & (wrapped_row < delta_row)).flatten(1).any(1)
    col_wrap = (linked & (wrapped_col < delta_col)).flatten(1).any(1)

    # Label propagation, twice over: once on the torus and once without the
    # wrap. Both loops are [batch, count, count] per iteration, which is the
    # scorer's memory high-water mark - `masked_fill` on an expanded view keeps
    # it to one allocation per step instead of the two `torch.where` needs.
    index = torch.arange(count, device=subs.device)
    labels = index.expand(batch, count).clone()
    adjacency = linked | eye
    for _ in range(count):
        spread = labels[:, None, :].expand(batch, count, count)
        labels = spread.masked_fill(~adjacency, count).min(dim=2).values
    components = (labels == index).sum(1)

    spans = _winds_both_axes(linked, delta_row, wrapped_row,
                             delta_col, wrapped_col, centres, geometry)

    # Connectivity WITHOUT the wrap: are the distributors one network when a
    # single copy is pasted with no neighbour? A tile can be one network on the
    # torus and three separate grids on its own, because the wires that joined
    # them crossed the seam. Nothing shows as unpowered when that happens - each
    # grid powers its own buildings - which is exactly why it has to be scored
    # rather than eyeballed.
    physical = ((delta_row ** 2 + delta_col ** 2) <= limit ** 2) & ~eye
    labels = index.expand(batch, count).clone()
    adjacency = physical | eye
    for _ in range(count):
        spread = labels[:, None, :].expand(batch, count, count)
        labels = spread.masked_fill(~adjacency, count).min(dim=2).values
    alone = (labels == index).sum(1)

    return components, row_wrap, col_wrap, spans, alone


def _winds_both_axes(linked, delta_row, wrapped_row, delta_col, wrapped_col,
                     centres, geometry):
    """Do the graph's CYCLES wind around both axes?

    Having a wrap link is not enough and the difference is what was costing
    almost every candidate: a wrap link that is a bridge carries no cycle, so
    the tiled field still falls apart. Measured before this term existed,
    17019 of 17019 GPU networks passed the wrap test and 3 passed the real one.

    Method, on 15 nodes: flood the graph from node 0 carrying a potential -
    the winding accumulated on the way - then every non-tree link closes a
    cycle whose winding is `p_i - p_j - w`. The lattice those vectors generate
    has rank 2 exactly when some pair of them has a nonzero determinant, which
    is the test here. The INDEX of that lattice is left to
    `network.periodic_certificate` on the CPU: it needs a gcd over every pair,
    it only matters for the handful of networks that get this far, and being
    wrong in the optimistic direction here costs one exact check.
    """
    batch, count = centres.shape[0], centres.shape[1]
    device = centres.device

    # which image each link reaches: -1, 0 or +1 on each axis
    # winding[i, j] is the image of j that lies near i: the shift that has to
    # be ADDED to j to bring it within reach of i. A j below i on the grid is
    # reached by pulling its copy up, hence the minus.
    row_shift = torch.where(
        wrapped_row < delta_row,
        -torch.sign(centres[:, None, :, 0] - centres[:, :, None, 0]),
        torch.zeros_like(delta_row))
    col_shift = torch.where(
        wrapped_col < delta_col,
        -torch.sign(centres[:, None, :, 1] - centres[:, :, None, 1]),
        torch.zeros_like(delta_col))
    winding = torch.stack([row_shift, col_shift], dim=-1)

    potential = torch.zeros(batch, count, 2, device=device)
    visited = torch.zeros(batch, count, dtype=torch.bool, device=device)
    visited[:, 0] = True
    for _ in range(count):
        reachable = linked & visited[:, :, None] & ~visited[:, None, :]
        source = reachable.float().argmax(dim=1)
        gained = reachable.any(dim=1)
        rows = torch.arange(batch, device=device)[:, None].expand(batch, count)
        columns = torch.arange(count, device=device)[None, :].expand(batch, count)
        proposed = potential[rows, source] + winding[rows, source, columns]
        potential = torch.where(gained[:, :, None], proposed, potential)
        visited = visited | gained

    # propagation set p_j = p_i + w_ij, so a link is consistent exactly when
    # p_i + w_ij - p_j is zero. Every tree link is; the rest close a cycle and
    # the residual IS its winding.
    cycles = (potential[:, :, None, :] + winding - potential[:, None, :, :])
    cycles = torch.where(linked[..., None], cycles, torch.zeros_like(cycles))
    cycles = cycles.flatten(1, 2)

    # rank 2 iff some pair of cycle windings spans an area
    determinant = (cycles[:, :, None, 0] * cycles[:, None, :, 1]
                   - cycles[:, :, None, 1] * cycles[:, None, :, 0])
    return determinant.abs().flatten(1).max(dim=1).values > 0.5


def _colour_defect(poles):
    """How many of the two colour congruences the pole placement breaks.

    docs/02-model.md 2.7: an exact cover forces (m0 - m3) and (m1 - m2) to be
    multiples of 3, where mk counts poles on colour k = 2*(row%2) + (col%2).
    """
    if poles.shape[1] == 0:
        # a cell can afford no poles at all, and no poles means no imbalance
        return torch.zeros(poles.shape[0], device=poles.device)
    colour = 2 * (poles[..., 0] % 2) + (poles[..., 1] % 2)
    counts = torch.stack([(colour == k).sum(1) for k in range(4)], dim=1)
    first = (counts[:, 0] - counts[:, 3]) % 3
    second = (counts[:, 1] - counts[:, 2]) % 3
    return (first != 0).float() + (second != 0).float()


# --- the search ------------------------------------------------------------

def admissible_patterns(poles_count):
    """Every way to split `poles_count` poles over the four colours that an
    exact cover allows.

    For the 10-pole cell this is 30 of the 286 splits - see
    `network.admits_colour_completion` and docs/02-model.md 2.7. Drawing a
    chain's pattern from this list is what turns the colour cut from a term in
    the score into an invariant of the search.
    """
    patterns = []
    for first in range(poles_count + 1):
        for second in range(poles_count + 1 - first):
            for third in range(poles_count + 1 - first - second):
                pattern = (first, second, third,
                           poles_count - first - second - third)
                if netmod.admits_colour_completion(pattern):
                    patterns.append(pattern)
    return patterns


def colour_slots(patterns, batch, device, generator):
    """One colour per pole slot per chain, drawn from the admissible list."""
    if not patterns or sum(patterns[0]) == 0:
        return torch.zeros(batch, 0, dtype=torch.long, device=device)
    table = torch.tensor(patterns, device=device)
    picked = table[torch.randint(len(patterns), (batch,), device=device,
                                 generator=generator)]
    return torch.repeat_interleave(
        torch.arange(4, device=device).expand(batch, 4).flatten(),
        picked.flatten()).view(batch, -1)

def sample(geometry, batch, subs_count, poles_count, generator, slots=None):
    """Draw a random network, with each pole on the colour its slot demands."""
    subs = geometry.legal_sub[torch.randint(
        len(geometry.legal_sub), (batch, subs_count), device=geometry.device,
        generator=generator)]
    if slots is None:
        poles = geometry.legal_pole[torch.randint(
            len(geometry.legal_pole), (batch, poles_count),
            device=geometry.device, generator=generator)]
    else:
        poles = torch.zeros(batch, poles_count, dtype=torch.long,
                            device=geometry.device)
        for colour in range(4):
            bag = geometry.legal_pole_by_colour[colour]
            hit = slots == colour
            count = int(hit.sum())
            if count:
                poles[hit] = bag[torch.randint(len(bag), (count,),
                                               device=geometry.device,
                                               generator=generator)]
    return (torch.stack([subs // geometry.cols, subs % geometry.cols], dim=-1),
            torch.stack([poles // geometry.cols, poles % geometry.cols], dim=-1))


def draw_pole(geometry, slots, rows, slot_index, generator):
    """A fresh legal position for one pole per chain, on its own colour."""
    wanted = slots[rows, slot_index]
    picked = torch.zeros(len(rows), dtype=torch.long, device=geometry.device)
    for colour in range(4):
        bag = geometry.legal_pole_by_colour[colour]
        hit = wanted == colour
        count = int(hit.sum())
        if count:
            picked[hit] = bag[torch.randint(len(bag), (count,),
                                            device=geometry.device,
                                            generator=generator)]
    return picked


def seed_state(geometry, networks, batch, subs_count, poles_count, device):
    """Fill the chains from networks already known to be good.

    The walk measurement is the reason this exists. Among neighbours of a
    network that packs, roughly half of those satisfying every stated condition
    pack too; among networks drawn from anywhere on the board, none of 60 did.
    Annealing from noise is therefore looking for a needle, and annealing from a
    known network is walking a manifold that demonstrably has neighbours.
    """
    subs = torch.zeros(batch, subs_count, 2, dtype=torch.long, device=device)
    poles = torch.zeros(batch, poles_count, 2, dtype=torch.long, device=device)
    for index in range(batch):
        substations, medium = networks[index % len(networks)]
        subs[index] = torch.tensor(substations[:subs_count], device=device)
        poles[index] = torch.tensor(medium[:poles_count], device=device)
    slots = 2 * (poles[..., 0] % 2) + (poles[..., 1] % 2)
    return subs, poles, slots


def load_seeds(path, subs_count, poles_count):
    """Networks from a gpu_stage_a.py file or an oracle_dataset.py JSONL.

    From a JSONL only the rows the oracle accepted are taken - seeding from a
    refuted network would defeat the point.
    """
    text = Path(path).read_text()
    networks = []
    if text.lstrip().startswith("{") and '"networks"' in text[:2000]:
        rows = json.loads(text)["networks"]
    else:
        rows = [json.loads(line) for line in text.splitlines() if line.strip()]
        rows = [r for r in rows if r.get("packs") or (r.get("power_kw") or 0) > 0]
    for row in rows:
        substations = [tuple(x) for x in row["substations"]]
        poles = [tuple(x) for x in row["medium_poles"]]
        if len(substations) == subs_count and len(poles) == poles_count:
            networks.append((substations, poles))
    return networks


def anneal(geometry, *, batch, steps, subs_count, poles_count, seed,
           temperature, cycles=8, jitter=0.7, span=4, report=None,
           seeds=None, wrap=True, standalone=False):
    """Parallel annealing: every chain moves one distributor per step.

    Distributor placement is a SET, so there is no ordering to respect and no
    reason to move through it sequentially - which is what makes thousands of
    independent chains the natural shape for this search.
    """
    generator = torch.Generator(device=geometry.device)
    generator.manual_seed(seed)
    if seeds:
        subs, poles, slots = seed_state(geometry, seeds, batch, subs_count,
                                        poles_count, geometry.device)
    else:
        patterns = admissible_patterns(poles_count)
        slots = colour_slots(patterns, batch, geometry.device, generator)
        subs, poles = sample(geometry, batch, subs_count, poles_count,
                             generator, slots)
    score = violations(subs, poles, geometry, wrap, standalone)
    best = score.clone()
    solved = []
    seen = set()

    # A sawtooth rather than a single ramp. One long cool-down parks every
    # chain in whatever basin it started near; repeated reheating lets a chain
    # that has run out of improving moves climb out and try again, which is
    # what turns this from a hill climber into a search.
    cycle = max(1, steps // max(1, cycles))
    for step in range(steps):
        heat = temperature * (1.0 - (step % cycle) / cycle) + 0.05
        # A cell can spend its whole network budget on substations - the
        # 200-panel, 6-substation cell has no poles at all - so the split has
        # to cope with an empty pole set rather than assume one exists.
        if not poles_count:
            move_pole = torch.zeros(batch, dtype=torch.bool,
                                    device=geometry.device)
        elif not subs_count:
            move_pole = torch.ones(batch, dtype=torch.bool,
                                   device=geometry.device)
        else:
            move_pole = torch.rand(batch, device=geometry.device,
                                   generator=generator) < (
                poles_count / (poles_count + subs_count))

        new_subs, new_poles = subs.clone(), poles.clone()
        # A legendary cell can afford no substations at all - poles buy more
        # reach per tile there - so the substation side needs the same guard
        # the pole side has.
        sub_slot = (torch.randint(subs_count, (batch,), device=geometry.device,
                                  generator=generator) if subs_count
                    else torch.zeros(batch, dtype=torch.long,
                                     device=geometry.device))
        pole_slot = (torch.randint(poles_count, (batch,),
                                   device=geometry.device,
                                   generator=generator) if poles_count
                     else torch.zeros(batch, dtype=torch.long,
                                      device=geometry.device))
        rows = torch.arange(batch, device=geometry.device)

        # Two move kinds. A teleport draws a fresh legal position anywhere -
        # it escapes, but it is a blunt instrument once a network is nearly
        # right. A jitter nudges one object a few tiles, which is what repairs
        # the last unreachable corner or the last overlap. Most proposals are
        # jitters for that reason.
        local = torch.rand(batch, device=geometry.device,
                           generator=generator) < jitter
        offsets = torch.randint(-span, span + 1, (batch, 2, 2),
                                device=geometry.device, generator=generator)

        if subs_count:
            sub_far = geometry.legal_sub[torch.randint(
                len(geometry.legal_sub), (batch,), device=geometry.device,
                generator=generator)]
            sub_far = torch.stack([sub_far // geometry.cols,
                                   sub_far % geometry.cols], dim=-1)
            sub_near = subs[rows, sub_slot] + offsets[:, 0]
            sub_near[:, 0] %= geometry.rows
            sub_near[:, 1] %= geometry.cols
            sub_move = torch.where(local[:, None], sub_near, sub_far)
            # a jitter can land on a fixed building; keep the old position then
            sub_flat = sub_move[:, 0] * geometry.cols + sub_move[:, 1]
            sub_ok = geometry.legal_sub_mask[sub_flat]
            sub_move = torch.where(sub_ok[:, None], sub_move,
                                   subs[rows, sub_slot])

        if poles_count:
            pole_far = draw_pole(geometry, slots, rows, pole_slot, generator)
            pole_far = torch.stack([pole_far // geometry.cols,
                                    pole_far % geometry.cols], dim=-1)
            # doubled offsets: two tiles on an axis is the same colour, so a
            # jitter cannot break the pattern the chain committed to
            pole_near = poles[rows, pole_slot] + 2 * offsets[:, 1]
            pole_near[:, 0] %= geometry.rows
            pole_near[:, 1] %= geometry.cols
            pole_move = torch.where(local[:, None], pole_near, pole_far)
            pole_flat = pole_move[:, 0] * geometry.cols + pole_move[:, 1]
            pole_ok = geometry.legal_pole_mask[pole_flat]
            pole_move = torch.where(pole_ok[:, None], pole_move,
                                    poles[rows, pole_slot])
            new_poles[rows, pole_slot] = pole_move

        if subs_count:
            new_subs[rows, sub_slot] = sub_move
        new_subs = torch.where(move_pole[:, None, None], subs, new_subs)
        new_poles = torch.where(move_pole[:, None, None], new_poles, poles)

        candidate = violations(new_subs, new_poles, geometry, wrap,
                               standalone)
        delta = candidate - score
        accept = (delta <= 0) | (torch.rand(
            batch, device=geometry.device, generator=generator)
            < torch.exp(-delta / heat))
        subs = torch.where(accept[:, None, None], new_subs, subs)
        poles = torch.where(accept[:, None, None], new_poles, poles)
        score = torch.where(accept, candidate, score)
        best = torch.minimum(best, score)

        hits = (score < 0.5).nonzero().flatten()
        if hits.numel():
            for index in hits.tolist():
                key = (tuple(sorted(map(tuple, subs[index].tolist()))),
                       tuple(sorted(map(tuple, poles[index].tolist()))))
                if key not in seen:
                    seen.add(key)
                    solved.append(key)
            # Kick the chains that succeeded rather than restarting them.
            # A full restart throws away the ~1500 steps it took to reach the
            # feasible region and makes every network cost that again; moving
            # two poles keeps the chain in the neighbourhood, where valid
            # networks are dense, and still guarantees a different one.
            if poles_count:
                kick = torch.randint(poles_count, (len(hits), 2),
                                     device=geometry.device,
                                     generator=generator)
                for column in range(2):
                    fresh = draw_pole(geometry, slots, hits, kick[:, column],
                                      generator)
                    poles[hits, kick[:, column]] = torch.stack(
                        [fresh // geometry.cols, fresh % geometry.cols],
                        dim=-1)
            elif subs_count:
                # nothing to kick but the substations
                kick = torch.randint(subs_count, (len(hits),),
                                     device=geometry.device,
                                     generator=generator)
                fresh = geometry.legal_sub[torch.randint(
                    len(geometry.legal_sub), (len(hits),),
                    device=geometry.device, generator=generator)]
                subs[hits, kick] = torch.stack(
                    [fresh // geometry.cols, fresh % geometry.cols], dim=-1)
            score[hits] = violations(subs[hits], poles[hits], geometry,
                                     wrap, standalone)

        if report and step % report == 0:
            print(f"  step {step:>6}  best {best.min().item():>7.1f}  "
                  f"median {score.median().item():>7.1f}  "
                  f"networks {len(solved):>4}", flush=True)

    return solved, best.min().item()


# --- exact verification, on the CPU ---------------------------------------

def verify(config, substations, poles, cell=None):
    """Re-check a GPU network with the package's own exact tests.

    The GPU score is a fast surrogate. Everything it claims is re-derived here
    from `network.py`, so a bug in a kernel cannot put a bad network into the
    output file.
    """
    torus_cols = config.cols
    sub_roots = [r * torus_cols + c for r, c in substations]
    pole_roots = [r * torus_cols + c for r, c in poles]
    picked = ([(root, config.substation) for root in sub_roots]
              + [(root, config.medium_pole) for root in pole_roots])

    try:
        netmod._reject_overlaps(config, tuple(sub_roots), tuple(pole_roots))
    except netmod.NetworkError as error:
        return False, f"overlap: {error}"

    unreached = _unreached(config, sub_roots, pole_roots)
    if unreached:
        return False, f"{unreached} tile(s) out of placement reach"

    certificate = netmod.periodic_certificate(config, picked)
    if certificate["components"] != 1:
        return False, f"{certificate['components']} components"
    if not certificate["one_network"]:
        return False, (f"tiles into separate networks (winding rank "
                       f"{certificate['winding_rank']}, index "
                       f"{certificate['lattice_index']})")

    pattern = netmod.colour_pattern(config, pole_roots)
    if not netmod.admits_colour_completion(pattern):
        return False, f"colour pattern {pattern} admits no panel completion"

    # The last and strongest of the cheap tests: cover propagation (docs/19).
    # Run to a fixpoint it refuses essentially every network Stage B refuses,
    # for about 30 ms, so a network that survives it is worth an oracle call in
    # a way one that has only passed the geometric conditions is not.
    if cell is not None:
        from factorio_solar.backends import cpsat

        if cpsat.presolve_refutes(config, substations=sub_roots,
                                  medium_poles=pole_roots, panels=cell.panels,
                                  accumulators=cell.accumulators):
            return False, "refuted by cover propagation"
    return True, "ok"


def _unreached(config, sub_roots, pole_roots):
    from factorio_solar.geometry import Torus

    torus = Torus(config.rows, config.cols, config.periodic)
    reached = set()
    for roots, spec in ((sub_roots, config.substation),
                        (pole_roots, config.medium_pole)):
        lo, hi = netmod.placement_window(config, spec)
        for root in roots:
            reached.update(int(t) for t in torus.window(root, lo, hi))
    return torus.area - len(reached)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("config", type=Path)
    parser.add_argument("--batch", type=int, default=8192,
                        help="independent annealing chains")
    parser.add_argument("--steps", type=int, default=4000)
    parser.add_argument("--temperature", type=float, default=6.0)
    parser.add_argument("--cycles", type=int, default=8,
                        help="reheat this many times over the run")
    parser.add_argument("--jitter", type=float, default=0.7,
                        help="share of proposals that nudge rather than "
                             "teleport")
    parser.add_argument("--span", type=int, default=4,
                        help="how far a nudge may move an object")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--seeds", type=Path, default=None,
                        help="start every chain from one of these networks "
                             "instead of from a random board; takes a "
                             "gpu_stage_a.py file or an oracle_dataset.py "
                             "JSONL, from which only accepted rows are used")
    parser.add_argument("--standalone", action="store_true",
                        help="also require the distributors to form ONE "
                             "network without the wrap, which is what a single "
                             "pasted copy needs. Reach and the winding "
                             "certificate stay on the torus: a tile at the "
                             "edge is legitimately covered by a building that "
                             "hangs outside the box, so demanding in-box reach "
                             "would reject the author's own tile.")
    parser.add_argument("--propagation", action="store_true",
                        help="also run cover propagation on each emitted "
                             "network (~30 ms each, docs/19); refuses nearly "
                             "everything the oracle would refuse")
    parser.add_argument("--report", type=int, default=250)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    config = cfgmod.load(args.config)
    settings = config.network
    cell = chartmod.cell(config, int(settings["panels"]),
                         int(settings["substations"]))

    device = torch.device(args.device)
    if device.type == "cuda" and not torch.cuda.is_available():
        print("cuda is not available; use --device cpu to run anyway")
        return 2
    geometry = Geometry(config, device)

    print(f"run          {config.name}")
    print(f"cell         {cell.describe()}")
    print(f"composition  {cell.substations} substations + {cell.spare_tiles} poles")
    print(f"device       {device} "
          f"({torch.cuda.get_device_name(0) if device.type == 'cuda' else 'cpu'})")
    print(f"connectivity {'one grid standalone AND tileable' if args.standalone else 'one grid on the torus'}")
    print(f"chains       {args.batch}, {args.steps} steps")
    if args.seeds:
        print(f"seeded from  {args.seeds}")
    print(flush=True)

    started = time.perf_counter()
    solved, best = anneal(
        geometry, batch=args.batch, steps=args.steps,
        subs_count=cell.substations, poles_count=cell.spare_tiles,
        seed=args.seed, temperature=args.temperature, cycles=args.cycles,
        jitter=args.jitter, span=args.span, report=args.report,
        seeds=load_seeds(args.seeds, cell.substations, cell.spare_tiles)
        if args.seeds else None, standalone=args.standalone)
    elapsed = time.perf_counter() - started

    print(f"\nsearch       {args.batch * args.steps / elapsed / 1e6:.2f}M "
          f"candidate evaluations/s over {elapsed:.1f}s")
    print(f"best score   {best:.1f}")
    print(f"networks     {len(solved)} distinct")

    verified = []
    for substations, poles in solved:
        ok, reason = verify(config, list(substations), list(poles),
                            cell if args.propagation else None)
        if ok:
            verified.append({"substations": [list(p) for p in substations],
                             "medium_poles": [list(p) for p in poles]})
        else:
            print(f"  rejected by the exact check: {reason}")
    print(f"verified     {len(verified)}/{len(solved)} pass every exact test")

    if args.out and verified:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps({
            "run": config.name,
            "cell": {"panels": cell.panels, "accumulators": cell.accumulators,
                     "substations": cell.substations,
                     "poles": cell.spare_tiles,
                     "power_kw": float(cell.power_kw)},
            "networks": verified,
        }, indent=2) + "\n")
        print(f"written      {args.out}")
    return 0 if verified else 1


if __name__ == "__main__":
    raise SystemExit(main())
