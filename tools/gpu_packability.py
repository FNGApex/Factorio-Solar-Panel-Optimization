"""A learned stand-in for the Stage B oracle: how much power will this network host?

The project can now state several NECESSARY conditions a network must satisfy -
reach, the roboport's own power, no overlap, no uncoverable tile, one electric
network on the torus, one electric network once the tile is repeated, and the
colour cut. None of them is sufficient. Networks that satisfy every one of them
were still refuted by Stage B, and the residual structure is not something this
project has managed to write down.

That is a well-posed learning problem rather than a fishing expedition: the
target is exactly the part of the oracle our closed-form conditions miss.

What it predicts, and why not packability
-----------------------------------------
Not "does this network pack the target cell". That label is false almost
everywhere - a walk outwards from the one network known to pack found a frontier
of three - so it carries no gradient. It predicts CAPACITY: the power the
network can host, which every network has and which orders them by how close
they are to the answer.

The architecture is the problem's own symmetry
----------------------------------------------
Circular padding in every layer, because the tile is a torus and a network
shifted by one tile is the same network. Global average pooling at the head, so
the prediction cannot depend on where the search happened to put the origin.
There are no fully connected layers over positions for the same reason.

    .venv-gpu/bin/python tools/gpu_packability.py train \
        results/capacity_span4.jsonl --epochs 40 --out results/packability.pt

    .venv-gpu/bin/python tools/gpu_packability.py rank \
        results/gpu_pool.json --model results/packability.pt

It ranks, it does not decide. A false positive costs one 0.03 s oracle call; a
false negative costs a missed candidate. Every network this model likes is still
proved or refused by CP-SAT before it counts for anything.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import torch                                                # noqa: E402
import torch.nn as nn                                       # noqa: E402
import torch.nn.functional as F                             # noqa: E402

from factorio_solar import config as cfgmod                 # noqa: E402
from factorio_solar import network as netmod                # noqa: E402


CHANNELS = 3        # substation footprints, poles, fixed buildings


def to_image(config, substations, poles, reserved_mask):
    """A network as a 3-channel picture of the tile.

    Footprints rather than anchors: a substation occupies 2x2, and the packer
    cares where the occupied tiles are, not where the anchor happens to sit.
    """
    rows, cols = config.rows, config.cols
    image = torch.zeros(CHANNELS, rows, cols)
    for row, column in substations:
        for r in range(config.substation.size):
            for c in range(config.substation.size):
                image[0, (row + r) % rows, (column + c) % cols] = 1.0
    for row, column in poles:
        image[1, row % rows, column % cols] = 1.0
    image[2] = reserved_mask
    return image


def reserved_image(config):
    rows, cols = config.rows, config.cols
    mask = torch.zeros(rows * cols)
    for tile in netmod.reserved_tiles(config):
        mask[tile] = 1.0
    return mask.view(rows, cols)


class CircularBlock(nn.Module):
    """Conv, norm, activation - with the torus wrap built into the padding."""

    def __init__(self, inputs, outputs, kernel=3):
        super().__init__()
        self.pad = kernel // 2
        self.conv = nn.Conv2d(inputs, outputs, kernel)
        self.norm = nn.GroupNorm(8, outputs)

    def forward(self, x):
        x = F.pad(x, (self.pad,) * 4, mode="circular")
        return F.silu(self.norm(self.conv(x)))


class Packability(nn.Module):
    """Network image -> predicted capacity, in kW.

    Wide kernels early: a substation's supply area is 18 tiles across, so the
    receptive field has to span that before the head can say anything useful
    about coverage. Global average pooling makes the answer invariant to where
    the tile's origin is, which is true of the problem and would otherwise have
    to be learned from data.
    """

    def __init__(self, width=64):
        super().__init__()
        self.stem = nn.Sequential(
            CircularBlock(CHANNELS, width, 5),
            CircularBlock(width, width, 5),
            CircularBlock(width, width, 3),
            CircularBlock(width, width, 3),
            CircularBlock(width, width, 3),
        )
        self.head = nn.Sequential(nn.Linear(2 * width, width), nn.SiLU(),
                                  nn.Linear(width, 1))

    def forward(self, x):
        features = self.stem(x)
        pooled = torch.cat([features.mean(dim=(2, 3)),
                            features.amax(dim=(2, 3))], dim=1)
        return self.head(pooled).squeeze(-1)


def load_rows(paths):
    rows = []
    for path in paths:
        for line in Path(path).read_text().splitlines():
            if line.strip():
                rows.append(json.loads(line))
    return rows


def build_packs_dataset(config, rows, device):
    """Images and a 0/1 packability label, for cells that HAVE positives.

    The 8316 cell does not - its packable set is three networks - but the 8358
    cell does: exploring outwards from the decoded tile found 238 packing
    networks against 442 proven infeasible, which is a trainable balance. Rows
    the oracle left undecided are dropped rather than counted as failures,
    because a timeout is not a proof.
    """
    reserved = reserved_image(config)
    images, targets = [], []
    for row in rows:
        if row.get("packs") is None:
            continue
        images.append(to_image(config, [tuple(x) for x in row["substations"]],
                               [tuple(x) for x in row["medium_poles"]],
                               reserved))
        targets.append(1.0 if row["packs"] else 0.0)
    return (torch.stack(images).to(device),
            torch.tensor(targets, dtype=torch.float32, device=device))


def build_dataset(config, rows, device):
    """Images and capacities, dropping rows the oracle never actually judged.

    Rows refuted by a cheap condition are kept and given a capacity of zero:
    they are real examples of networks that cannot work, they cost nothing to
    label, and leaving them out would train the model only on the survivors of
    a filter it is meant to replace.
    """
    reserved = reserved_image(config)
    images, targets = [], []
    for row in rows:
        if row.get("power_kw") is None:
            continue
        images.append(to_image(config, [tuple(x) for x in row["substations"]],
                               [tuple(x) for x in row["medium_poles"]],
                               reserved))
        targets.append(float(row["power_kw"]))
    return (torch.stack(images).to(device),
            torch.tensor(targets, dtype=torch.float32, device=device))


def spearman(a, b):
    """Rank correlation - the metric that matches how the model is used."""
    def rank(values):
        order = values.argsort()
        ranks = torch.zeros_like(values)
        ranks[order] = torch.arange(len(values), dtype=values.dtype,
                                    device=values.device)
        return ranks
    ra, rb = rank(a), rank(b)
    ra = ra - ra.mean()
    rb = rb - rb.mean()
    return float((ra * rb).sum() / (ra.norm() * rb.norm() + 1e-12))


def roc_auc(scores, labels):
    """Probability a random positive outranks a random negative."""
    order = scores.argsort()
    ranks = torch.zeros_like(scores)
    ranks[order] = torch.arange(len(scores), dtype=scores.dtype,
                                device=scores.device) + 1
    positives = labels > 0.5
    count_positive = int(positives.sum())
    count_negative = len(labels) - count_positive
    if not count_positive or not count_negative:
        return float("nan")
    rank_sum = float(ranks[positives].sum())
    return ((rank_sum - count_positive * (count_positive + 1) / 2)
            / (count_positive * count_negative))


def train(args):
    device = torch.device(args.device)
    config = cfgmod.load(args.config)
    rows = load_rows(args.data)
    images, targets = (build_packs_dataset(config, rows, device)
                       if args.target == "packs"
                       else build_dataset(config, rows, device))
    if len(images) < 32:
        print(f"only {len(images)} usable rows; label more before training")
        return 1

    generator = torch.Generator().manual_seed(args.seed)
    order = torch.randperm(len(images), generator=generator).to(device)
    split = int(len(order) * 0.85)
    train_index, valid_index = order[:split], order[split:]

    classify = args.target == "packs"
    scale = (torch.tensor(1.0, device=device) if classify
             else targets[train_index].std().clamp(min=1.0))
    centre = (torch.tensor(0.0, device=device) if classify
              else targets[train_index].mean())
    if classify:
        share = float(targets[train_index].mean())
        print(f"labels       {int(targets[train_index].sum())} pack, "
              f"{len(train_index) - int(targets[train_index].sum())} refuted "
              f"({100 * share:.1f}% positive)")
    print(f"rows         {len(images)} ({len(train_index)} train, "
          f"{len(valid_index)} validation)")
    print(f"capacity     mean {centre.item():.1f} kW, sd {scale.item():.1f} kW")
    print(f"device       {device}\n", flush=True)

    model = Packability(args.width).to(device)
    optimiser = torch.optim.AdamW(model.parameters(), lr=args.lr,
                                  weight_decay=1e-4)
    schedule = torch.optim.lr_scheduler.OneCycleLR(
        optimiser, max_lr=args.lr, total_steps=args.epochs * max(
            1, math.ceil(len(train_index) / args.batch)))

    for epoch in range(args.epochs):
        model.train()
        shuffled = train_index[torch.randperm(len(train_index),
                                              device=device)]
        total = 0.0
        for start in range(0, len(shuffled), args.batch):
            chunk = shuffled[start:start + args.batch]
            predicted = model(images[chunk])
            loss = (F.binary_cross_entropy_with_logits(predicted,
                                                       targets[chunk])
                    if classify
                    else F.smooth_l1_loss((targets[chunk] - centre) / scale,
                                          predicted))
            optimiser.zero_grad(set_to_none=True)
            loss.backward()
            optimiser.step()
            schedule.step()
            total += float(loss) * len(chunk)

        model.eval()
        with torch.no_grad():
            raw = model(images[valid_index])
            truth = targets[valid_index]
            if classify:
                measure = f"AUC {roc_auc(raw, truth):>6.3f}"
                top = raw.argsort(descending=True)[:max(1, len(raw) // 10)]
                measure += f"  precision@10% {float(truth[top].mean()):>5.2f}"
            else:
                predicted = raw * scale + centre
                measure = (f"MAE {float((predicted - truth).abs().mean()):>7.1f}"
                           f" kW  spearman {spearman(predicted, truth):>6.3f}")
        if epoch % max(1, args.epochs // 10) == 0 or epoch == args.epochs - 1:
            print(f"  epoch {epoch:>3}  train {total / len(shuffled):.4f}  "
                  f"val {measure}", flush=True)

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        torch.save({"state": model.state_dict(), "width": args.width,
                    "centre": float(centre), "scale": float(scale),
                    "target": args.target, "rows": len(images)}, args.out)
        print(f"\nwritten      {args.out}")
    return 0


def rank(args):
    device = torch.device(args.device)
    config = cfgmod.load(args.config)
    checkpoint = torch.load(args.model, map_location=device, weights_only=True)
    model = Packability(checkpoint["width"]).to(device)
    model.load_state_dict(checkpoint["state"])
    model.eval()

    data = json.loads(Path(args.networks).read_text())
    reserved = reserved_image(config)
    images = torch.stack([
        to_image(config, [tuple(x) for x in net["substations"]],
                 [tuple(x) for x in net["medium_poles"]], reserved)
        for net in data["networks"]]).to(device)
    with torch.no_grad():
        scores = model(images) * checkpoint["scale"] + checkpoint["centre"]

    order = scores.argsort(descending=True)
    print(f"ranked {len(order)} network(s) by predicted capacity\n")
    for position, index in enumerate(order[:args.top].tolist(), 1):
        net = data["networks"][index]
        print(f"  {position:>3}. {float(scores[index]):>8.1f} kW  "
              f"subs={net['substations']}")
    if args.out:
        Path(args.out).write_text(json.dumps({
            "run": data.get("run"),
            "cell": data.get("cell"),
            "networks": [data["networks"][i] for i in order.tolist()],
            "predicted_kw": [float(scores[i]) for i in order.tolist()],
        }, indent=2) + "\n")
        print(f"\nwritten      {args.out}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path,
                        default=ROOT / "config" / "runs"
                        / "nauvis_normal_permanent_target8316kw_stage-a.toml")
    parser.add_argument("--device", default="cuda")
    sub = parser.add_subparsers(dest="command", required=True)

    fit = sub.add_parser("train", help="fit the model to labelled networks")
    fit.add_argument("data", nargs="+")
    fit.add_argument("--epochs", type=int, default=40)
    fit.add_argument("--batch", type=int, default=256)
    fit.add_argument("--lr", type=float, default=3e-3)
    fit.add_argument("--width", type=int, default=64)
    fit.add_argument("--seed", type=int, default=0)
    fit.add_argument("--target", choices=("capacity", "packs"),
                     default="capacity",
                     help="'capacity' regresses the power a network can host; "
                          "'packs' classifies the oracle's yes/no, which needs "
                          "a cell that actually has positives")
    fit.add_argument("--out", type=Path, default=None)

    order = sub.add_parser("rank", help="score a pool of candidate networks")
    order.add_argument("networks")
    order.add_argument("--model", type=Path, required=True)
    order.add_argument("--top", type=int, default=20)
    order.add_argument("--out", type=Path, default=None)

    args = parser.parse_args(argv)
    return train(args) if args.command == "train" else rank(args)


if __name__ == "__main__":
    raise SystemExit(main())
